#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Four modes in the same GCC pass manager. Check each output only after timed compilation."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

from manager import HERE
sys.path.insert(0, str(HERE.parent/"pass_cost"))
from observe import ALL, TOOL, Job, compiler, digest, jobs, prefixes, require, tasks
from driver import ENV, TIMEOUT

SIDES = ("normal", "todo", "masks", "both")
ORDERS = [[SIDES[(i+j)%4] for j in (0, 1, 3, 2)] for i in range(4)]
COUNTERS = ("work", "empty", "passes", "local", "whole")
RECORD = re.compile(rb"^igcc-work ((?:[0-9]+ ){4}[0-9]+)\n", re.M)
COST = ("main", "addkitoperation", "tasks", "lexer")
HEAVY = ("messagemanager", "settings")


def invoke(job, tool, mode, measure, extra=()):
    job.reset()
    env = dict(ENV, IGCC_EXPERIMENT_MANAGER=mode)
    cmd = [tool,*job.flags,"-c",job.source,"-o","/dev/null"] if measure else job.command(tool)
    start = monotonic_ns()
    p = subprocess.run([*cmd,*extra], cwd=job.cwd, env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=TIMEOUT)
    elapsed = monotonic_ns()-start
    require(not p.stdout, "unexpected stdout")
    if measure:
        require(not p.returncode and not p.stderr, ("failed to compile", p.stderr[:600]))
        return elapsed
    counts, stderr = None, p.stderr
    if mode == "count":
        one, = RECORD.findall(stderr)
        counts = dict(zip(COUNTERS, map(int, one.split()), strict=True))
        stderr = RECORD.sub(b"",stderr)
    product = job.result(p.returncode, stderr, elapsed)
    require(not product.deps or b".gch" not in product.deps, "PCH dependency")
    return product, counts


def outputs(job, tool):
    row = {}
    for side in (*SIDES,"count","exp2"):
        mode = side if side != "exp2" else "normal"
        result, counts = invoke(job, tool if side != "exp2" else TOOL, mode, False)
        result.success()
        require(not result.diagnostics, ("unexpected diagnostic", result.diagnostics[:320]))
        row[side] = result.signatures()
        require(row[side] == row["normal"], ("different outputs",side))
        if counts is not None:
            seen = counts
    return dict(counters=seen, products=row)


def show(key, rows):
    base = median(r["normal"] for r in rows)
    ratios = []
    for mode in SIDES[1:]:
        change = median(r[mode]/r["normal"] for r in rows)-1
        ratios.append(f"{mode} {change:+.2%} ({sum(r[mode]<r['normal'] for r in rows)}/{len(rows)})")
    print(key, f"{base/1e6:.1f} ms", *ratios, flush=True)


def run(root, opt):
    plan = dict(jobs(root, opt.archive, opt.qt, opt.cases))
    require(set(plan) == set(opt.cases), "unexpected set of jobs")
    report = dict(format=1, jobs=1, runs=opt.rounds, archive=prefixes.ARCHIVE_SHA,
                  tasks=tasks.PIN, harness=digest(Path(__file__).read_bytes()),
                  workload=digest((HERE.parent/"pass_cost/observe.py").read_bytes()),
                  compiler=compiler(opt.driver), reference=compiler(TOOL),
                  unit=digest((opt.driver.parent/"passes.cc").read_bytes()), cases={})
    for key, job in plan.items():
        print("benchmark", key, flush=True)
        row = report["cases"][key] = dict(source=digest(job.source.read_bytes()),
            options=digest(b"\0".join(a.replace(str(root), "<ROOT>").encode() for a in job.flags)), times=[])
        for i in range(-1, opt.rounds):
            order = ORDERS[i%4]
            times = dict(order=order)
            for side in order:
                times[side] = invoke(job, opt.driver, side, True)
            if i >= 0:
                row["times"].append(times)
        show(key, row["times"])
    for key, job in plan.items():
        item = report["cases"][key]
        item.update(outputs(job,opt.driver))
        print(key,"counts", list(item["counters"].values()),flush=True)
    return report


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("driver", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("qt", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--rounds", choices=(4,8,12,16,24), type=int, default=8)
    cli.add_argument("--cases", choices=ALL, nargs="+", default=COST)
    opts = cli.parse_args()
    opts.driver = opts.driver.resolve(strict=True)
    require(len(set(opts.cases)) == len(opts.cases) and not opts.output.exists(), "existing output or duplicate input")
    with TemporaryDirectory() as folder:
        data = run(Path(folder).resolve(), opts)
    with opts.output.open("xb") as dest:
        dest.write(gzip.compress((json.dumps(data, sort_keys=True,separators=(",",":"))+"\n").encode(), mtime=0))
