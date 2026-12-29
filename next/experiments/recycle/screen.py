#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time a one-block return policy in the same cc1plus process image, then compare outputs."""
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

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"siblings"))
from creator import Job, compiler, digest, group, prefixes, require, unpack
from driver import ENV, TIMEOUT

SIDES = ("control", "args", "context", "both")
ORDERS = [[SIDES[(i+j)%4] for j in (0, 1, 3, 2)] for i in range(4)]
REFERENCE = Path("/usr/lib/igcc/toolchains/16/bin/g++")
COUNTS = re.compile(rb"^igcc-recycle ((?:[0-9]+ ){3}[0-9]+)\n", re.M)
SYNTH = b"""#define SUM(a,b) ((a)+(b))
#define DOUBLED(x) SUM(x, x)
#define M 7
#define PICK(a,...) a __VA_OPT__(+ (__VA_ARGS__))
static const int a[] = {
"""+b"PICK(DOUBLED(M), SUM(3,4)),\n"*20000+b"};\n"
STAGES = {"pp": ["-E", "-o", "/dev/null"], "parse": ["-fsyntax-only"], "object": ["-c", "-o", "/dev/null"]}


def cases(root, archive):
    unpack(root, archive)
    a = root/"synthetic.cpp"
    a.write_bytes(SYNTH)
    yield "macro-heavy", Job(root, a, root, ["-std=c++20"], 0)
    jobs, _ = group(root, "lua")
    for name in ("settings.cpp", "messagemanager.cpp"):
        job, = (j for j in jobs if j.source.name == name)
        yield name, job
    yield "lexer", group(root, "lexer")[0][0]


def perform(job, tool, mode, flags):
    args = [tool, *job.flags, *flags, job.source]
    env = dict(ENV)
    if mode != "control":
        env["IGCC_EXPERIMENT_RECYCLE"] = mode
    start = monotonic_ns()
    p = subprocess.run(args, cwd=job.cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT)
    ns = monotonic_ns()-start
    require(not p.stdout, ("unexpected stdout", p.stdout[:96]))
    return p, ns


def signature(job, tool, mode, stage, expected=0):
    job.reset()
    flags = ["-E" if stage == "pp" else "-c", "-o", job.obj, "-MD", "-MF", job.dep, "-MT", job.target]
    p, _ = perform(job, tool, mode, flags)
    stderr = p.stderr
    counts = None
    if mode == "count":
        raw, = COUNTS.findall(stderr)
        counts = list(map(int, raw.split()))
        stderr = COUNTS.sub(b"", stderr)
    require(p.returncode == expected, (stage, mode, p.returncode, stderr[-350:]))
    obj = job.obj.read_bytes() if job.obj.is_file() else b""
    dep = job.dep.read_bytes() if job.dep.is_file() else b""
    require((obj and dep) if not expected else (not obj and stderr), "invalid output files")
    item = dict(status=p.returncode, obj=digest(obj), deps=digest(dep), stderr=digest(stderr),
                size=len(obj), dep_bytes=len(dep), diagnostic_bytes=len(stderr))
    job.reset()
    return item, counts


def verify_outputs(job, tool, stage, expected=0):
    outputs = {}
    for name in (*SIDES, "count", "exp2"):
        driver, mode = (REFERENCE, "control") if name == "exp2" else (tool, name)
        item, stats = signature(job, driver, mode, stage, expected)
        outputs[name] = item
        if stats is not None:
            counts = stats
        require(item == outputs["control"], (name, stage, "unexpected output"))
    return dict(products=outputs, counters=counts)


def show(name, trial):
    rows = trial["times"]
    base = median(r["control"] for r in rows)
    fields = []
    for side in SIDES[1:]:
        ratio = median(r[side]/r["control"] for r in rows)
        wins = sum(r[side] < r["control"] for r in rows)
        fields.append(f"{side} {100*(ratio-1):+.2f}% ({wins}/{len(rows)})")
    print(f"{name} {base/1e6:.1f} ms", *fields, flush=True)


def run(root, args):
    jobs = dict(cases(root, args.archive))
    doc = dict(format=1, jobs=1, rounds=args.rounds, compiler=compiler(args.tool), reference=compiler(REFERENCE),
               archive=prefixes.ARCHIVE_SHA, harness=digest(Path(__file__).read_bytes()), stages=args.stages,
               sources={key:digest(job.source.read_bytes()) for key, job in jobs.items()}, tests={})
    for stage in args.stages:
        for name, job in jobs.items():
            if name == "macro-heavy" and stage != "pp":
                continue
            key = name+"-"+stage
            row = doc["tests"][key] = dict(times=[])
            for i in range(-1, args.rounds):
                item = dict(order=ORDERS[i%4])
                for side in item["order"]:
                    p, elapsed = perform(job, args.tool, side, STAGES[stage])
                    require(not p.returncode and not p.stderr, (key, side, p.returncode, p.stderr[:350]))
                    item[side] = elapsed
                if i >= 0:
                    row["times"].append(item)
            show(key, row)
    # No counters, extra output files or reference compiles in the timed phase.
    doc["checks"] = {}
    for key, job in jobs.items():
        result = verify_outputs(job, args.tool, "pp")
        doc["checks"][key] = result
        if "object" in args.stages and key != "macro-heavy":
            doc["checks"][key+"-object"] = verify_outputs(job, args.tool, "object")
        print(key, "calls and returns by site", result["counters"], flush=True)
    return doc


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--rounds", choices=(4, 8, 12, 16, 24), type=int, default=12)
    cli.add_argument("--stages", nargs="+", choices=STAGES, default=["pp", "parse"])
    args = cli.parse_args()
    args.tool = args.tool.resolve()
    args.archive = args.archive.resolve()
    require(not args.output.exists() and len(set(args.stages)) == len(args.stages), "existing output or repeat")
    with TemporaryDirectory() as tmp:
        report = run(Path(tmp).resolve(), args)
    with args.output.open("xb") as stream:
        stream.write(gzip.compress((json.dumps(report, sort_keys=True, indent=2)+"\n").encode(), mtime=0))
