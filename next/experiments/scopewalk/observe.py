#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare only products between a probe and a control, and collect counters."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
from platform import machine, system
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"qtscreen"))
from run import CASES, MANIFEST, cc

FIELDS = "calls steps max zero one missing elapsed".split()


def check(ok):
    if not ok:
        raise ValueError("unexpected scope measurement")


def arguments():
    cli = ArgumentParser(description=__doc__)
    for name in ("base", "probe", "output"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--sysroot", type=Path, default=Path("/"))
    cli.add_argument("--private", type=Path)
    return cli.parse_args()


def measure(image, path, opts, work, prefix):
    asm, dep = work/"probe.s", work/"probe.d"
    for p in (asm, dep):
        p.unlink(missing_ok=True)
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000",
               TMPDIR=str(work/"tmp"))
    command = [image,*opts,"-MD",dep,"-MT","probe.o",path,"-o",asm]
    start = monotonic_ns()
    child = subprocess.run(command, cwd=work, env=env, capture_output=True, timeout=180)
    elapsed = monotonic_ns() - start
    check(not child.returncode and not child.stdout and asm.stat().st_size and dep.stat().st_size)
    markers, diagnostics = [], []
    for line in child.stderr.splitlines(keepends=True):
        if line.startswith(prefix):
            markers.append(line[len(prefix):].decode("ascii").split())
        else:
            diagnostics.append(line)
    return (cc.digest(asm), cc.digest(dep), diagnostics), elapsed, markers


def collect(args, prefix, decode, extra=None):
    """Check each probe against uninstrumented GCC at the same paths and flags."""
    src = args.source.resolve(strict=True)
    base, probe = (p.resolve(strict=True) for p in (args.base, args.probe))
    opts = cc.options(args.sysroot.resolve(strict=True), src,
                      args.private.resolve(strict=True) if args.private else None)
    check(cc.digest(src/"QmlPuppetCommunication.cmake") == MANIFEST["cmake"])
    pins = [cc.digest(p) for p in (base,probe)]
    check(pins[0] != pins[1])
    results = {}
    with TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        (work/"tmp").mkdir()
        cases = {k:(src/path, opts) for k,path in CASES.items()}
        if extra:
            cases.update(extra(work))
        for name, (path, flags) in cases.items():
            before = cc.digest(path)
            if name in CASES:
                check(before == MANIFEST["hashes"][CASES[name]])
            result, wall, logs = measure(probe, path, flags, work, prefix)
            reference, _, unused = measure(base, path, flags, work, prefix)
            check(not unused and result == reference and cc.digest(path) == before)
            results[name] = dict(wall=wall, counts=decode(logs))
    check(pins == [cc.digest(p) for p in (base,probe)])
    return dict(host=[system(),machine()], units=results)


def parse(lines):
    counts = {}
    for name, *values in lines:
        check(name not in counts and all(v.isdecimal() for v in values))
        counts[name] = dict(zip(FIELDS, map(int, values), strict=True))
    check(set(counts) == {"leave","push","pop"})
    return counts


def summary(data):
    units = data["units"]
    check(set(units) == set(CASES))
    total = sum(row["wall"] for row in units.values())
    result = {}
    for key in ("leave","push","pop"):
        entries = [row["counts"][key] for row in units.values()]
        for d, row in zip(entries, units.values(), strict=True):
            check(set(d) == set(FIELDS) and all(type(v) is int and v>=0 for v in d.values()))
            check(0 <= d["elapsed"] <= row["wall"] and row["wall"] > 0)
            check(d["zero"]+d["one"] <= d["calls"] and d["missing"] <= d["calls"])
            check(d["max"] <= d["steps"] <= d["calls"] * d["max"])
            check(d["steps"] >= d["one"]+2*(d["calls"]-d["one"]-d["zero"]))
        s = {k:sum(d[k] for d in entries) for k in FIELDS}
        s["max"] = max(d["max"] for d in entries)
        s["share"] = s["elapsed"]/total
        result[key] = s
    return dict(wall_ns=total, **result)


if __name__ == "__main__":
    args = arguments()
    result = collect(args, b"scope-probe ", parse)
    print(summary(result))
    with args.output.open("x") as out:
        json.dump(result, out, indent=2)
        out.write("\n")
