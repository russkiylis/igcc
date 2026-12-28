#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure a fresh series of 6 to 64 real qmlcachegen outputs, including the first parse."""
from argparse import ArgumentParser
from contextlib import nullcontext
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

from prepare import Branch, HERE, REFERENCE, compiler, digest, generate, require
sys.path.insert(0, str(HERE.parent/"siblings"))
from creator import product, signatures


def series(jobs, tool, shared):
    result = dict(rows=[])
    start = monotonic_ns()
    with Branch(jobs[0], tool) if shared else nullcontext() as parent:
        if parent:
            result.update(setup_ns=parent.setup_ns, rss_kib=parent.rss_kib, tokens=parent.tokens,
                          search=parent.observe())
        for job in jobs:
            value = parent.sibling(job.source) if shared else job.direct(tool)
            record = product(value, job)
            require(b"/QtQml/qqmlprivate.h" in value.deps, "wrong dependency list")
            result["rows"].append(record)
    result["ns"] = monotonic_ns() - start
    return result


def run(cwd, tool, sources, count, opt, pairs):
    info, jobs = generate(cwd, sources, count, opt)
    data = dict(format=1, inputs=info, jobs=1, opt=opt, pairs=[], compiler=compiler(tool),
                reference=compiler(REFERENCE), scripts={k: digest((HERE/k).read_bytes())
                for k in ("screen.py", "inputs.py", "prepare.py", "inputs.json")})
    previous = None
    for i in range(pairs):
        order = ["direct", "shared"] if not i % 2 else ["shared", "direct"]
        row = dict(order=order)
        for k in order:
            value = row[k] = series(jobs, tool, k == "shared")
            if previous is None:
                previous = signatures(value)
            require(signatures(value) == previous, "different object, depfile or diagnostics")
            print(opt, i+1, k, len(jobs), round(value["ns"]/1e9, 3), flush=True)
        data["pairs"].append(row)
    # Outside the paired timer, verify against the unchanged release.
    data["released"] = series(jobs, REFERENCE, False)
    require(signatures(data["released"]) == previous, "released output")
    print(len(jobs), "matching release objects, dependencies and diagnostic streams", flush=True)
    return data


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("sources", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--count", type=int, default=6, choices=range(6, 65))
    cli.add_argument("--pairs", type=int, default=1, choices=range(1, 11))
    cli.add_argument("--level", type=int, choices=(0, 2, 3), default=0)
    args = cli.parse_args()
    require(not args.output.exists(), "output exists")
    with TemporaryDirectory() as tmp:
        doc = run(Path(tmp).resolve(), args.tool.absolute(), args.sources.resolve(), args.count,
                  "-O"+str(args.level), args.pairs)
    with args.output.open("x") as stream:
        json.dump(doc, stream, sort_keys=True, indent=2)
        stream.write("\n")
