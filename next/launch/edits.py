#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay fresh edits on linked CMake projects with the installed igcc-lab CLI."""
from argparse import ArgumentParser
from collections import defaultdict
from contextlib import contextmanager
import gzip
import json
import os
from pathlib import Path
import select
import shlex
import shutil
from statistics import median
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile
from time import monotonic_ns

from projects import CXX, GROUPS, LAUNCH, PIN, ROOT, configure, digest, extract, outputs, prefixes, qml, query, require
from source_edits import EDITS, sequence

SIDES = ("plain", "default", "live")
ORDERS = tuple(SIDES[i:]+SIDES[:i] for i in range(len(SIDES)))
CONTROLS = ("Action.qml", "Button.qml", "CheckBox.qml", "ToolButton.qml")
EPOCH = 1735689600


def fingerprint(obj):
    return digest(json.dumps(obj, sort_keys=True).encode())


def changes(name, data):
    if name in EDITS:
        return sequence(data, name)[1]
    require(name in CONTROLS, name)
    marker = b"\nT."+name[:-4].encode()+b" {"
    require(data.count(marker) == 1 and b"igccLocalRevision" not in data, name)
    return {str(n): data.replace(marker, marker+f"\n    property int igccLocalRevision: {n}\n".encode())
            for n in (1, 2)}


def recent(earlier, later):
    if later.startswith(earlier):
        return later[len(earlier):]
    # Ninja may rewrite v6, keeping only the most recent entry per output.
    # The next invocation then appends its own edges. Check the complete
    # compacted prefix, independent of the order in its hash table.
    old, new = earlier.splitlines(), later.splitlines()
    require(old and new and old[0] == new[0] and old[0].startswith(b"# ninja log"), "log header")
    latest = {line.split(b"\t")[3]: line for line in old[1:]}
    kept = len(latest)
    require(len(new) > 1+kept and set(new[1:kept+1]) == set(latest.values()),
            ("unexpected Ninja log rewrite", len(old), len(new), kept,
             len(set(new[1:kept+1]) & set(latest.values()))))
    return b"\n".join(new[kept+1:])


def intervals(lines, program):
    # Ninja can log multiple outputs for one command. Within one invocation
    # the command hash and start/end times identify an edge for these fixtures.
    edges = defaultdict(set)
    for line in lines.splitlines():
        if line.startswith(b"# ninja log"):
            continue
        start, end, _, name, h = line.split(b"\t")
        a, b = int(start), int(end)
        require(0 <= a <= b, "bad Ninja clock")
        edges[a, b, h].add(Path(os.fsdecode(name)).name)
    events = defaultdict(list)
    counts = defaultdict(int)
    for (a, b, _), names in edges.items():
        if program in names:
            kind = "link"
        elif any(k.endswith(".a") for k in names):
            kind = "archive"
        elif any(k.endswith(".o") for k in names):
            kind = "compile"
        else:
            kind = "other"
        counts[kind] += 1
        events[a].append((kind, 1))
        events[b].append((kind, -1))
    active = defaultdict(int)
    duration = defaultdict(int)
    last = 0
    for t in sorted(events):
        if t > last:
            kinds = [kind for kind, n in active.items() if n]
            label = ("overlap" if len(kinds) > 1 else kinds[0] if kinds else "gap")
            duration[label] += t-last
        for kind, change in events[t]:
            active[kind] += change
        last = t
    require(counts["link"] == 1 and counts["compile"] > 0, ("incomplete Ninja log", dict(counts)))
    return dict(edges=dict(counts), ms=dict(duration))


def inspect_qml(folder, src, names, owners, targets):
    # Verify *all* the embedded files on every step, including the edited ones.
    deps = {}
    for entry in query(folder, "ninja", "-t", "deps").strip().split("\n\n"):
        lines = entry.splitlines()
        target = lines[0].partition(": #deps")[0]
        if target in targets:
            paths = [line.strip() for line in lines[1:] if line.strip()]
            require("(VALID)" in lines[0] and paths and not any(k.endswith(".gch") for k in paths), "deps")
            deps[target] = dict(obj=digest((folder/target).read_bytes()), count=len(paths),
                                deps=digest("\n".join(paths).encode()))
    require(set(deps) == set(targets), ("incomplete Ninja dependencies", set(targets)-set(deps)))
    generated = {p.name: qml.generated(p, name) for p, name in owners.items()}
    exe = folder/"probe"
    with TemporaryDirectory(dir=folder) as runtime:
        env = dict(qml.QT, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", QT_HASH_SEED="0",
                   XDG_RUNTIME_DIR=runtime, XDG_CACHE_HOME=runtime)
        env.pop("QML_DISABLE_DISK_CACHE", None)
        result = subprocess.run([exe, *names], cwd=folder, env=env, capture_output=True, timeout=30)
    expected = "".join(f"{k} {digest((src/k).read_bytes())}\n" for k in names)
    expected += "Action.qml ready\nButton.qml ready\n"
    require(not result.returncode and result.stdout == expected.encode() and not result.stderr,
            ("QML application", result.returncode, result.stderr[:360], result.stdout[-98:]))
    return dict(binary=digest(exe.read_bytes()), probe=digest(result.stdout), objects=deps, generated=generated)


def product_change(previous, now, name):
    require(previous["binary"] != now["binary"] and set(previous["objects"]) == set(now["objects"]),
            "missing relink")
    changed = []
    for target, old in previous["objects"].items():
        current = now["objects"][target]
        # qmlcachegen can add C++ includes when a new QML property appears.
        # Only the edited generated unit may change its dependency list. All
        # outputs, including this list, must still match at the same edit across compilers.
        generated = name in CONTROLS and target.endswith("/probe_"+name[:-4]+"_qml.cpp.o")
        if not generated:
            require(old["deps"] == current["deps"] and old["count"] == current["count"],
                    ("dependency change", target))
        if old["obj"] != current["obj"]:
            changed.append(target)
    if name in EDITS:
        require(len(changed) == 1 and changed[0].endswith("/"+name+".o")
                and previous["archives"] != now["archives"], ("unexpected C++ delta", name, changed))
    else:
        key = "probe_"+name[:-4]+"_qml.cpp"
        require({k for k in now["generated"] if now["generated"][k] != previous["generated"][k]} == {key}
                and any(k.endswith("/"+key+".o") for k in changed)
                and previous["probe"] != now["probe"], ("unexpected QML delta", name, changed))
    return sorted(changed)


@contextmanager
def builder(root, folder, side, record, interactive_command=None):
    if side in ("default", "plain"):
        def step():
            start = monotonic_ns()
            result = subprocess.run(["cmake", "--build", folder, "--parallel", "2"], cwd=folder,
                                    capture_output=True, env=qml.ENV, timeout=300)
            elapsed = monotonic_ns()-start
            require(not result.returncode, (result.returncode, result.stdout[-500:], result.stderr[-500:]))
            return elapsed

        yield step
        return
    report = root/"session.json"
    entry = interactive_command or ["igcc-lab", "build", folder, "--interactive"]
    cmd = [*entry, "-j2", "--report", report, "--verbose"]
    if side == "checked":
        cmd.append("--check")
    with TemporaryFile() as log:
        proc = None

        def step():
            nonlocal proc
            start = monotonic_ns()
            if proc is None:
                proc = subprocess.Popen(cmd, cwd=folder, env=qml.ENV, stdin=subprocess.PIPE,
                                        stdout=log, stderr=subprocess.PIPE)
            else:
                proc.stdin.write(b"\n")
                proc.stdin.flush()
            text = b""
            fd = proc.stderr.fileno()
            while b"Enter to rebuild" not in text:
                remaining = 300-(monotonic_ns()-start)/1e9
                require(remaining > 0 and select.select([fd], [], [], remaining)[0], "build prompt timed out")
                chunk = os.read(fd, 65536)
                if not chunk:
                    log.seek(max(0, log.tell()-800))
                    raise ValueError(("unexpected session exit", text[-600:], log.read()))
                text = text[-4096:]+chunk
            return monotonic_ns()-start

        try:
            yield step
        finally:
            if proc is not None:
                start = monotonic_ns()
                try:
                    proc.stdin.close()  # EOF is equivalent to q.
                    proc.wait(timeout=40)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    raise
                finally:
                    proc.stderr.close()
                record["close_ns"] = monotonic_ns()-start
    require(proc is not None and proc.returncode == 0, "nonzero CLI status")
    record["report"] = json.loads(report.read_text())
    report.unlink()


def run(root, args):
    qml.ENV.update(QT_HASH_SEED="0", LC_ALL="C.UTF-8")
    sdk = args.project == "sdktool"
    orders = {"balanced": ORDERS, "pilot": [("live",)], "checked": [("checked",)],
              "pair": [("live", "default")]}[args.mode]
    count = GROUPS[args.project]
    if sdk:
        src = extract(root, args.input)
    else:
        src, names = qml.fixture(root, args.input, count)
    originals = {name: (src/name).read_bytes() for name in (EDITS if sdk else CONTROLS)}
    plan = [(name, change, body) for name, original in originals.items()
            for change, body in changes(name, original).items()]
    tools = dict(live=CXX, default=CXX, checked=CXX)
    if args.mode == "balanced":
        tools["plain"] = qml.baseline(root, args.plain)
    doc = dict(format=1, project=args.project, source=prefixes.ARCHIVE_SHA if sdk else PIN,
               mode=args.mode, jobs=2, opt=0, harness=digest(Path(__file__).read_bytes()),
               original={k: digest(v) for k, v in originals.items()},
               edits=[dict(file=k, change=c, source=digest(data)) for k, c, data in plan],
               client=digest(LAUNCH.read_bytes()), engine=qml.compiler(Path("/usr/lib/igcc-lab/cxx")),
               reference=qml.compiler(CXX), products=[], runs=[])
    if "plain" in tools:
        doc["plain"] = qml.compiler(tools["plain"])

    def one(side):
        folder = root/"build"
        for name, original in originals.items():
            (src/name).write_bytes(original)
            os.utime(src/name, (EPOCH, EPOCH))
        compiler = tools[side]
        if sdk:
            _, _, targets = configure(folder, src, compiler, False)
        else:
            _, owners, targets, _ = qml.configure(folder, src, compiler, names, False, "-O0")
        if side in ("live", "checked"):
            query(root, "cmake", "-S", src, "-B", folder, "-DCMAKE_CXX_COMPILER_LAUNCHER="+str(LAUNCH))
        require(all(not (folder/k).exists() for k in targets), "dirty build")
        commands = json.loads((folder/"compile_commands.json").read_text())
        flags = {}
        for row in commands:
            driver, *rest = shlex.split(row["command"])
            require(driver == str(compiler) and row["directory"] == str(folder), "compiler configuration")
            flags[row["output"]] = rest
        require(sorted(flags) == targets, "different target list")
        key = digest(json.dumps(flags, sort_keys=True).replace(str(root), "<ROOT>").encode())
        require(key == doc.setdefault("options", key), "different flags")
        trial = dict(side=side, steps=[], close_ns=0)
        log = folder/".ninja_log"
        snapshot = log.read_bytes() if log.exists() else b""
        previous = None
        with builder(root, folder, side, trial) as step:
            for i, (name, _, body) in enumerate([("", "", b""), *plan]):
                if i:
                    (src/name).write_bytes(body)
                ns = step()
                updated = log.read_bytes()
                ninja = intervals(recent(snapshot, updated), "sdktool" if sdk else "probe")
                snapshot = updated
                now = outputs(folder, targets) if sdk else inspect_qml(folder, src, names, owners, targets)
                if i:
                    diff = product_change(previous, now, name)
                    require(len(diff) <= ninja["edges"]["compile"], "missing compile records")
                    if not doc["runs"]:
                        doc["edits"][i-1]["changed"] = diff
                if not doc["runs"]:
                    doc["products"].append(now)
                else:
                    expected = doc["products"][i]
                    if expected != now:
                        raise ValueError(("different products", side, i, name,
                                          [k for k in expected if expected[k] != now[k]],
                                          [k for k in targets if expected["objects"][k] != now["objects"][k]]))
                trial["steps"].append(dict(ns=ns, products=fingerprint(now), ninja=ninja))
                previous = now
        if "report" in trial:
            report = trial["report"]
            require(len(report["steps"]) == 1+len(plan), "incomplete report")
            for i, s in enumerate(report["steps"]):
                require(not s["status"] and s["served"] == (1 if i else count) and s["reused"] > 0
                        and s["verified"] == (s["served"] if side == "checked" else 0),
                        (i, "wrong coverage", s["results"]))
        doc["runs"].append(trial)
        cold = trial["steps"][0]["ns"]
        edits = sum(k["ns"] for k in trial["steps"][1:])
        print(args.project, side, "clean", round(cold/1e9, 3), len(plan), "edits",
              round(edits/1e9, 3), "s", flush=True)
        shutil.rmtree(folder)

    for order in orders:
        for side in order:
            one(side)
    for side in orders[0]:
        total = [sum(item["ns"] for item in trial["steps"][1:]) for trial in doc["runs"] if trial["side"] == side]
        print(side, "median edits", median(total)/1e9)
    return doc


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("project", choices=GROUPS)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=("pilot", "pair", "checked", "balanced"), default="pilot")
    parser.add_argument("--plain", type=Path)
    args = parser.parse_args()
    args.input = args.input.resolve()
    if args.mode == "balanced":
        require(args.plain, "balanced mode requires --plain with the unmodified GCC front end")
        args.plain = args.plain.resolve()
    require(not args.output.exists(), "existing report")
    with TemporaryDirectory() as folder:
        result = run(Path(folder).resolve(), args)
    with args.output.open("xb") as stream:
        stream.write(gzip.compress((json.dumps(result, sort_keys=True, separators=(",", ":"))+"\n").encode(), mtime=0))
