#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnose the saved and remaining work separately from all paired timings."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from creator import HERE, compiler, digest, group, require, run, unpack
from driver import Job
sys.path.insert(0, str(HERE.parents[1]/"review"))
from phases import counters

FILES = ("messagemanager.cpp", "settings.cpp")


def measure(root, path, tool, rounds):
    unpack(root, path)
    jobs, meta = group(root, "lua")
    samples = {}
    for name in FILES:
        job, = [j for j in jobs if j.source.name == name]
        ordinary = job.direct(tool).success()
        require(not ordinary.diagnostics, "unexpected diagnostics")
        size = run(["size", job.obj], root)
        size.check_returncode()
        nm = run(["nm", "-S", "--defined-only", job.obj], root)
        nm.check_returncode()
        typ = Counter()
        for line in nm.stdout.splitlines():
            fields = line.split()
            if len(fields) == 4:
                typ[fields[2].decode("ascii")] += 1
        profiled = Job(job.cwd, job.source, job.out, [*job.flags, "-ftime-report"], job.cut, job.target)
        values = []
        for i in range(rounds):
            x = profiled.direct(tool).success()
            require((ordinary.obj, ordinary.deps) == (x.obj, x.deps), "profiling changed output")
            row = counters(x.diagnostics.decode("utf8"))
            values.append(row)
            print(name, i, sorted(row.items(), key=lambda x: -x[1])[:7], flush=True)
        samples[name] = dict(source=meta["files"][name], obj=digest(ordinary.obj),
                             deps=digest(ordinary.deps), symbols=typ,
                             sections=list(map(int, size.stdout.splitlines()[1].split()[:3])), values=values)
    return dict(format=1, tool=compiler(tool), options=meta["options"], files=samples, rounds=rounds)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--rounds", type=int, choices=[1, 2, 3, 4], default=2)
    args = cli.parse_args()
    require(not args.out.exists(), "output exists")
    with TemporaryDirectory() as tmp:
        doc = measure(Path(tmp).resolve(), args.archive, args.tool.absolute(), args.rounds)
    with args.out.open("x") as target:
        json.dump(doc, target, indent=2, sort_keys=True)
        target.write("\n")
