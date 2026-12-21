#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Small C++ workloads selected solely from the first stock Qt build on Ryzen."""
import argparse
from hashlib import sha256
import json
import lzma
import os
from pathlib import Path
import re
import shlex
import statistics
import subprocess
import tarfile
import tempfile
import time

import check

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / "releases/0.4.0/github"
LIST = HERE / "quick.json"
ORIGINAL = "/work/sources043"
GROUPS = (
    ("core", "SRC/qtbase/src/corelib/", 50),
    ("metatype", "SRC/qtbase/src/corelib/", 100),
    ("qml", "SRC/qtdeclarative/src/qml/", 50),
    ("quick", "SRC/qtdeclarative/src/quick/", 90),
    ("qml-test", "SRC/qtdeclarative/tests/auto/qml/", 100),
    ("qmlcache", "qmlcache", 50),
    ("moc", "moc", 90),
    ("resources", "resources", 50),
)
require = check.require


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def select():
    plan, _, db = check.plan(BASE / "plans", "real", "gcc")
    check.timing(BASE / "runs", "real-gcc", plan)
    log = check.read(BASE / "runs" / "real-gcc.ninja_log")
    elapsed = {}
    for row in log.decode().splitlines()[1:]:
        start, end, _, output, _ = row.split("\t")
        if output in plan:
            elapsed[output] = int(end) - int(start)
    targets = json.loads(check.read(BASE / "real-objects.json"))["objects"]
    chosen = []
    for title, prefix, p in GROUPS:
        pool = sorted((elapsed[k], k, name) for k, (lang, name, _) in plan.items()
                      if lang == "C++" and "/3rdparty/" not in name
                      and (name.startswith(prefix) if prefix.startswith("SRC/") else check.classify(name) == prefix))
        i = (len(pool) - 1) * p // 100
        ms, key, name = pool[i]
        chosen.append(dict(id=title, source=name, object=key, pool=len(pool), rank=i+1, percentile=p,
                           reference_ms=ms, object_sha256=targets[key][0]))
    require(len(set(x["object"] for x in chosen)) == len(GROUPS), "duplicate input")
    return dict(database_sha256=db, ninja_sha256=sha256(log).hexdigest(), cases=chosen)


def workload(gnu20=False):
    manifest = json.loads(LIST.read_text())
    if gnu20:
        manifest["std_override"] = "gnu++20"
    return manifest


def compiler_rows(manifest, database):
    blob = check.read(database)
    require(sha256(blob).hexdigest() == manifest["database_sha256"], "different Qt plan")
    all_rows = {r["output"]: r for r in json.loads(blob)}
    for case in manifest["cases"]:
        row = all_rows[case["object"]]
        cmd = shlex.split(row["command"])
        require(row["directory"] == ORIGINAL + "/real-gcc" and cmd[0] == "/usr/bin/g++"
                and cmd[-4:] == ["-o", row["output"], "-c", row["file"]], case["id"])
        require(row["file"].startswith(ORIGINAL + "/") and
                all(not x.startswith(("@", "-o", "-fplugin", "-B", "-specs", "-M", "-X", "-Wp,", "-Wa,"))
                    for x in cmd[1:-4]), "unexpected command")
        if "std_override" in manifest:
            require(manifest["std_override"] == "gnu++20" and
                    [arg for arg in cmd if arg.startswith("-std=")] == ["-std=gnu++17"], "unknown dialect")
            cmd[cmd.index("-std=gnu++17")] = "-std=gnu++20"
        yield case, cmd[1:-4], row["file"]


def environment():
    return dict(PATH="/usr/bin:/bin", LC_ALL="C", IGCC_CACHE="0", CCACHE_DISABLE="1",
                HOME="/nonexistent", SOURCE_DATE_EPOCH="1735689600")


def dependencies(root, flags, source):
    cmd = ["/usr/bin/g++", *flags, "-M", "-MT", "sample", source]
    output = subprocess.check_output(cmd, cwd=root / "real-gcc", env=environment())
    text = output.decode().replace("\\\n", " ")
    require(text.startswith("sample:"), "dependency output")
    names = set()
    for item in shlex.split(text[len("sample:"):]):
        path = Path(os.path.abspath(root / "real-gcc" / item))
        if path.is_relative_to("/usr"):
            continue
        require(path.is_relative_to(root) and path.resolve().is_relative_to(root), path)
        rel = path.relative_to(root)
        require(rel.parts[0] in ("src", "real-gcc") and path.is_file()
                and path.suffix not in (".o", ".so", ".a", ".gch", ".pch"), rel)
        names.add(str(rel))
    require(names and str(Path(source).relative_to(root)) in names, source)
    return names


def capture(manifest, archive):
    """Capture source and generated text from a trusted, already built tree. Never publish this archive."""
    root = Path(ORIGINAL)
    db = root / "real-gcc" / "compile_commands.json"
    paths = set()
    for case, flags, source in compiler_rows(manifest, db):
        require(digest(root / "real-gcc" / case["object"]) == case["object_sha256"], case["object"])
        files = dependencies(root, flags, source)
        print(case["id"], len(files), flush=True)
        paths.update(files)
    with tarfile.open(archive, "x:xz", dereference=True, preset=2) as tar:
        for name in sorted(paths):
            path = root / name
            require(b"\0" not in path.read_bytes(), "non-text dependency: " + name)
            info = tar.gettarinfo(str(path), arcname=name)
            require(info.isfile(), name)
            info.uid = info.gid = info.mtime = 0
            info.mode, info.uname, info.gname = 0o644, "", ""
            with path.open("rb") as f:
                tar.addfile(info, f)
    print(len(paths), "files", archive.stat().st_size, "bytes", digest(archive))


def trial(root, exe, case, flags, source, temp):
    obj = temp / (case["id"] + ".o")
    require(not obj.exists(), obj)
    timing = temp / "time.txt"
    cmd = ["/usr/bin/time", "-o", str(timing), "-f", "%M", exe, *flags, "-c", source, "-o", str(obj)]
    start = time.monotonic_ns()
    response = subprocess.run(cmd, cwd=root / "real-gcc", env=environment(), stderr=subprocess.PIPE)
    elapsed = time.monotonic_ns() - start
    if response.returncode:
        raise RuntimeError(response.stderr[-1600:].decode(errors="replace"))
    result = dict(id=case["id"], ns=elapsed, rss_kib=int(timing.read_text()), object_sha256=digest(obj),
                  stderr_sha256=sha256(response.stderr).hexdigest())
    obj.unlink()
    return result


def summarize(manifest, report):
    require(report["cases_sha256"] == sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest(),
            "unknown selection")
    expected = {case["id"]: case["object_sha256"] for case in manifest["cases"]}
    rounds = report["rounds"]
    require(rounds in (2, 4, 6, 8) and len(report["runs"]) == 2 * (rounds + 1), "wrong run count")
    laps = {"base": [], "candidate": []}
    reference = {}
    for i, run in enumerate(report["runs"]):
        side = ("base", "candidate", "candidate", "base")[i % 4]
        require(run["round"] == i//2 and run["side"] == side, "pair order")
        samples = run["samples"]
        require([s["id"] for s in samples] == list(expected), "different inputs")
        for sample in samples:
            key = (side, sample["id"])
            require(type(sample["ns"]) is int and sample["ns"] > 0 and sample["rss_kib"] > 0, key)
            for attr in ("object_sha256", "stderr_sha256"):
                require(re.fullmatch("[0-9a-f]{64}", sample[attr]), attr)
                require(reference.setdefault((key, attr), sample[attr]) == sample[attr], "unstable " + attr)
        if run["round"]:
            laps[side].append(sum(s["ns"] for s in samples))
    a, b = (statistics.median(laps[side]) for side in ("base", "candidate"))
    def matches(field):
        return sum(reference[(("base", k), field)] == reference[(("candidate", k), field)] for k in expected)
    return dict(seconds={k: [round(x/1e9, 6) for x in v] for k, v in laps.items()},
                median_seconds=[round(a/1e9, 6), round(b/1e9, 6)], speedup=round(a/b, 5),
                matches=matches("object_sha256"), diagnostics=matches("stderr_sha256"),
                original_matches=sum(reference[(("base", k), "object_sha256")] == v
                                     for k, v in expected.items()))


def check_reference(manifest, report):
    """Strict check for the first published run, separate from checking a new candidate."""
    summary = summarize(manifest, report)
    require(report["rounds"] == 4 and report["dependencies"] == 1357 and report["rebased_headers"] == 605,
            "unexpected 0.4.0 workload")
    require(report["archive_sha256"] == "8f462c9d575128205428b5ef922c816bf20774ea8a8b03ba176ab93ea3e33ee0",
            "different source archive")
    for side, driver, frontend in (
            ("base", "g++", "3064a74d411cc6a72fa3d8d2ce47d72925a42807d89d60618d8467b0eb10c948"),
            ("candidate", "ig++", "5a89e1cfa158909280c0f3d76b7fdff47efc62b602a66b2262abff0be64e5823")):
        entry = report["drivers"][side]
        require(entry["name"] == driver and entry["cc1plus_sha256"] == frontend, "unexpected compiler")
    require(summary["matches"] == summary["diagnostics"] == summary["original_matches"]
            == len(manifest["cases"]) == 8, "different object or diagnostics")
    return summary


def unpack(archive, root):
    """Rebase generated forwarding headers, leaving the archive and original sources alone."""
    old = b'#include "' + ORIGINAL.encode() + b'/'
    new = b'#include "' + os.fsencode(root) + b'/'
    count = 0
    with tarfile.open(archive, "r:xz") as tar:
        for member in tar:
            name = Path(member.name)
            require(member.isfile() and len(name.parts) > 1 and name.parts[0] in ("src", "real-gcc")
                    and ".." not in name.parts, "unexpected archive entry")
            data = tar.extractfile(member).read()
            if name.parts[0] == "real-gcc" and name.suffix == ".h" and data.startswith(old):
                require(data.count(b"\n") <= 1 and data.count(old) == 1, name)
                data = new + data[len(old):]
                count += 1
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as f:
                f.write(data)
    return count


def rebase_flags(flags, root):
    # Qt uses path-valued -D macros as runtime string literals. Moving them changes the object.
    result = []
    for arg in flags:
        if ORIGINAL in arg and not arg.startswith("-D"):
            require(arg.startswith("-I" + ORIGINAL + "/"), "unknown path option")
            arg = arg.replace(ORIGINAL, str(root))
        result.append(arg)
    if str(root) != ORIGINAL:
        result.append(f"-ffile-prefix-map={root}={ORIGINAL}")
    return result


def run(manifest, args, root):
    require(not args.result.exists() and not re.search(r"\s", str(root)), "use a fresh destination")
    count = unpack(args.archive, root)
    require(root.is_dir() and (root / "real-gcc").is_dir(), root)
    drivers = {"base": args.base.absolute(), "candidate": args.candidate.absolute()}
    require(all(x.is_file() and os.access(x, os.X_OK) for x in drivers.values()), drivers)
    jobs = []
    dependencies_all = {}
    for case, flags, source in compiler_rows(manifest, args.database):
        source = source.replace(ORIGINAL, str(root))
        flags = rebase_flags(flags, root)
        for name in dependencies(root, flags, source):
            if name not in dependencies_all:
                dependencies_all[name] = digest(root / name)
        jobs.append((case, flags, source))
    report = dict(cases_sha256=sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest(),
                  input_sha256=sha256(json.dumps(dependencies_all, sort_keys=True).encode()).hexdigest(),
                  archive_sha256=digest(args.archive), rebased_headers=count,
                  dependencies=len(dependencies_all), rounds=args.rounds, runs=[], drivers={})
    for side, exe in drivers.items():
        identity = subprocess.check_output([exe, "-print-prog-name=cc1plus"], env=environment()).decode().strip()
        require(Path(identity).is_absolute(), identity)
        report["drivers"][side] = dict(name=exe.name, driver_sha256=digest(exe), cc1plus_sha256=digest(Path(identity)))
    with tempfile.TemporaryDirectory() as folder:
        for n in range(args.rounds + 1):
            for side in list(drivers)[::1 if n % 2 == 0 else -1]:
                samples = [trial(root, drivers[side], *job, Path(folder)) for job in jobs]
                report["runs"].append(dict(round=n, side=side, samples=samples))
                print(n, side, round(sum(s["ns"] for s in samples)/1e9, 3), flush=True)
    with args.result.open("x") as f:
        json.dump(report, f, indent=2, sort_keys=True)
        f.write("\n")
    print(summarize(manifest, report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("select").add_argument("--write", action="store_true")
    modes.add_parser("capture").add_argument("archive", type=Path)
    verify = modes.add_parser("verify")
    verify.add_argument("result", type=Path)
    verify.add_argument("--reference", action="store_true", help="also require the published 0.4.0 identities")
    replay = modes.add_parser("run")
    replay.add_argument("archive", type=Path)
    replay.add_argument("result", type=Path)
    replay.add_argument("--database", type=Path, default=BASE / "plans/real-gcc/compile_commands.json")
    replay.add_argument("--rounds", type=int, choices=(2, 4, 6, 8), default=4)
    replay.add_argument("--base", type=Path, default=Path("/usr/bin/g++"))
    replay.add_argument("--candidate", type=Path, default=Path("/usr/bin/ig++"))
    for sub in (replay, verify):
        sub.add_argument("--gnu20", action="store_true", help="override -std=gnu++17 for a separate C++20 experiment")
    opts = parser.parse_args()
    if opts.mode == "select":
        selection = select()
        if opts.write:
            LIST.write_text(json.dumps(selection, sort_keys=True, indent=2) + "\n")
        require(selection == json.loads(LIST.read_text()), "stale workload selection")
        for case in selection["cases"]:
            print(case["id"], case["pool"], case["reference_ms"], Path(case["source"]).name)
    elif opts.mode == "verify":
        routine = check_reference if opts.reference else summarize
        require(not (opts.reference and opts.gnu20), "the 0.4.0 reference uses GNU++17")
        print(routine(workload(opts.gnu20), json.loads(opts.result.read_text())))
    else:
        require(os.getuid() != 0, "use an unprivileged account")
        if opts.mode == "capture":
            capture(json.loads(LIST.read_text()), opts.archive)
        else:
            with tempfile.TemporaryDirectory(prefix="qt-sample-") as td:
                run(workload(opts.gnu20), opts, Path(td).resolve())
