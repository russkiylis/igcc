#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure skipped decimal coverage in unmodified Qt Creator sources and test three Qt edits."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import chdir
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import direct
import store
import trial
from store import canonical, digest, need

MATH = "QtCore/qmath.h"
QUEUE = "QtConcurrent/qtconcurrentreducekernel.h"
REPORTER = "QtConcurrent/qtconcurrentiteratekernel.h"
C20 = ("-std=gnu++20",)
C17 = ("-std=gnu++17",)
SERIAL = (*C20, "-DQT_NO_CONCURRENT")
# These are new consumers of public headers. No upstream source text is embedded.
PROGRAMS = {
    "math": b"""#include <QtCore/qmath.h>
quint32 nextSize(quint32 v) { return qNextPowerOfTwo(v); }
""",
    "queue": b"""#include <QtConcurrent/QtConcurrent>
int queueLimit()
{
#ifdef QT_NO_CONCURRENT
    return 0;
#else
    return QtConcurrent::ReduceQueueStartLimit;
#endif
}
""",
    "reporter": b"""#include <QtConcurrent/QtConcurrent>
#include <QtCore/qlist.h>
static int plusOne(int x) { return x + 1; }
QList<int> increment(const QList<int> &xs)
{
#ifdef QT_NO_CONCURRENT
    QList<int> result;
    for (int i : xs)
        result.append(plusOne(i));
    return result;
#else
    return QtConcurrent::blockingMapped(xs, plusOne);
#endif
}
""",
}
EDITS = {"math": (MATH, 339, 1, 2), "queue": (QUEUE, 50, 20, 21), "reporter": (REPORTER, 73, 4, 5)}
FEATURE = re.compile(rb"(?m)^[ \t]*#[ \t]*define[ \t]+QT_FEATURE_\w+[ \t]+-?\d+[ \t]*$")


def scripts():
    return {p.name: digest(p.read_bytes()) for p in
            [HERE / "probe.py", *(HERE.parent / name for name in
              ("trial.py", "direct.py", "store.py", "generate.py", "regions.inc", "lookups.inc"))]}


def inventory(root, pattern):
    files = {}
    features = 0
    for path in sorted(root.glob(pattern)):
        if path.is_file() and not path.is_symlink():
            data = path.read_bytes()
            files[path.relative_to(root).as_posix()] = digest(data)
            features += len(FEATURE.findall(data))
    return dict(count=len(files), digest=digest(canonical(files)), feature_defines=features)


def pair(tool, source, flags):
    args = [*tool.flags, *flags, "-MD", "file.d", "-MT", "file.o", str(source), "-o", "file.s"]
    for instrument, image in ((False, tool.ref), (True, tool.trial)):
        for name in ("events", "search", "file.d", "file.s"):
            Path(name).unlink(missing_ok=True)
        env = dict(tool.env, TMPDIR=str(Path.cwd()))
        if instrument:
            env.update(IGCC_EXPERIMENT_REGIONS="events", IGCC_EXPERIMENT_SEARCH="search")
        p = subprocess.run([image, *args], env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=180)
        need(not p.returncode and not p.stdout and not p.stderr, (source.name, p.returncode, p.stderr[:400]))
        current = tuple(Path(name).read_bytes() for name in ("file.s", "file.d"))
        need(all(current), "empty assembly or dependencies")
        if not instrument:
            baseline = current
        else:
            need(current == baseline, "instrumented compilation disagrees with control")
    return *baseline, Path("events").read_bytes(), Path("search").read_bytes()


def trace(events):
    parsed = store.parse(events)
    counts = Counter()
    for row in events.splitlines()[1:-1]:
        kind, dev, ino, *_ = row.split()
        counts[(kind, (int(dev), int(ino)))] += 1
    return parsed, counts


def inode(header):
    st = header.stat()
    return st.st_dev, st.st_ino


def coverage(dep, events, search, roots):
    parsed, counts = trace(events)
    names = direct.queries(search)
    result = {}
    for label, root in roots.items():
        outcomes = Counter()
        eligible = {}
        observed = set()
        for plain in store.dependencies(dep):
            path = plain.resolve(strict=True)
            if not path.is_relative_to(root) or path.suffix != ".h":
                continue
            name = path.relative_to(root)
            if len(name.parts) != 2 or name in observed:
                continue
            observed.add(name)
            key = inode(path)
            if not counts[b"d", key]:
                outcomes["no_decimal"] += 1
            elif key not in parsed:
                outcomes["multiple_or_unknown"] += 1
            else:
                size, slots = parsed[key]
                data = path.read_bytes()
                if len(data) != size:
                    outcomes["size"] += 1
                    continue
                try:
                    store.mask(data, slots)
                except ValueError as e:
                    outcomes[str(e).replace(" ", "_")] += 1
                    continue
                actual, _, selected = direct.inspect(names, dep, path)
                need(selected == key and actual == data, "selected input changed")
                eligible[name.as_posix()] = len(slots)
        result[label] = dict(headers=len(observed), rejected=dict(outcomes), eligible=eligible)
    return result


def replacement(original, line, old, new):
    rows = original.splitlines(keepends=True)
    before, after = str(old).encode(), str(new).encode()
    need(1 <= line <= len(rows) and len(before) == len(after), "unsupported edit")
    matches = list(re.finditer(rb"(?<!\w)" + before + rb"(?!\w)", rows[line - 1]))
    need(len(matches) == 1, "expected one numeric token at selected line")
    off = sum(map(len, rows[:line - 1])) + matches[0].start()
    changed = original[:off] + after + original[off + len(before):]
    slot = off, len(before)
    need(store.mask(original, [slot]) == store.mask(changed, [slot]), "edit outside slot")
    return changed, slot


def experiment(tool, qt, creator, label):
    name, line, old, new = EDITS[label]
    header = qt / name
    need(not header.is_symlink() and header.resolve().is_relative_to(qt), "private copy only")
    source = Path(label + ".cc")
    source.write_bytes(PROGRAMS[label])
    configurations = ({"consumer17": (source, C17), "consumer20": (source, C20),
                       "creator17": (creator / trial.FILES[0], C17), "creator20": (creator / trial.FILES[0], C20)}
                      if label == "math" else {"enabled": (source, C20), "disabled": (source, SERIAL)})
    cache = Path("cache-" + label)
    cache.mkdir(mode=0o700)
    data = header.read_bytes()
    modified, slot = replacement(data, line, old, new)
    saved = {}
    report = dict(header=name, line=line, offset=slot[0], old=old, new=new,
                  before=digest(data), after=digest(modified), cases={})
    for case, (path, flags) in configurations.items():
        action = digest(canonical([str(Path.cwd()), str(path), digest(path.read_bytes()), flags,
                                   tool.flags, tool.identities, tool.env]))
        asm, dep, events, search = pair(tool, path, flags)
        saved[case] = asm, dep, action
        need(header in {p.resolve() for p in store.dependencies(dep)}, "missing dependency")
        direct.put(cache, action, dep, header, events, search, asm)
        need(direct.get(cache, action, header) == ("exact", asm, dep), "unmodified control")
        entry = cache / (cache / (action + "-latest")).read_text()
        slots = json.loads((entry / "meta").read_bytes())["slots"]
        _, counts = trace(events)
        key = inode(header)
        report["cases"][case] = dict(consumer=digest(path.read_bytes()), flags=list(flags),
            visits=counts[b"f", key], discarded=counts[b"d", key], stored=len(slots), selected=list(slot) in slots)
    header.write_bytes(modified)
    try:
        for case, (path, flags) in configurations.items():
            previous, deps, action = saved[case]
            hit = direct.get(cache, action, header)
            asm, dep, _, _ = pair(tool, path, flags)
            if hit is not None:
                need(hit == ("skipped", asm, dep), "stale direct result")
            row = report["cases"][case]
            row.update(decision="skipped" if hit is not None else "miss",
                       assembly_changed=asm != previous, dependencies_changed=dep != deps)
            print(label, case, row["decision"], "assembly changed", row["assembly_changed"], flush=True)
    finally:
        header.write_bytes(data)
    return report


def run(ref, traced, sysroot, source, parent):
    original = sysroot / "usr/include" / trial.TRIPLE / "qt6"
    need(re.search(rb'(?m)^#define QT_VERSION_STR "6\.8\.2"$',
                   (original / "QtCore/qconfig.h").read_bytes()), "need Qt 6.8.2")
    roots = dict(qt=original, creator=source)
    inputs = {k: inventory(v, "*/*.h") for k, v in roots.items()}
    with TemporaryDirectory(dir=parent) as tmp, chdir(tmp):
        qt = Path.cwd() / "qt6"
        shutil.copytree(original, qt, symlinks=True)
        need(inventory(qt, "*/*.h") == inputs["qt"], "header copy mismatch")
        tool = trial.Tool(ref, traced, sysroot, None, True)
        need(tool.identities["base"] != tool.identities["trace"], "independent frontend required")
        tool.flags = [s.replace(str(original), str(qt)).replace("../src/", str(source) + "/")
                      for s in tool.flags if not s.startswith("-std=")]
        need("-include" not in tool.flags, "injected header")
        units = {}
        for filename in trial.FILES:
            print("Qt Creator", filename, flush=True)
            path = source / filename
            _, dep, events, search = pair(tool, path, C20)
            units[path.name] = dict(source=digest(path.read_bytes()),
                groups=coverage(dep, events, search, dict(qt=qt, creator=source)))
        edits = {key: experiment(tool, qt, source, key) for key in EDITS}
    need({k: inventory(v, "*/*.h") for k, v in roots.items()} == inputs, "original headers changed")
    return dict(format=1, qt="6.8.2", target=trial.TRIPLE, images=tool.identities,
                scripts=scripts(), inputs=inputs, units=units, edits=edits)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    for key in ("control", "trace", "sysroot", "qmlcomm", "out"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--temp-parent", type=Path)
    opt = cli.parse_args()
    need(not opt.out.exists() and not opt.out.is_symlink(), "new result file required")
    report = run(*(x.resolve(strict=True) for x in (opt.control, opt.trace, opt.sysroot, opt.qmlcomm)),
                 opt.temp_parent.resolve(strict=True) if opt.temp_parent else None)
    raw = (json.dumps(report, sort_keys=True, indent=2) + "\n").encode()
    need(not re.search(rb"/(?:Users|private|tmp|home|work|Volumes)/", raw), "private output")
    with opt.out.open("xb") as dst:
        dst.write(raw)
