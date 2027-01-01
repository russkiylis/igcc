#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Probe extra GGC headroom on a fixed private Qt build, without changing installed defaults."""
from argparse import ArgumentParser
from dataclasses import replace
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import family as f
from family import p, require
from creator import unpack

OPTIONS = {"base":(), **{f"heap{m}":(f"--param=ggc-min-heapsize={m*1024}",)
                         for m in (448, 768, 1024, 1536)}}
FIELDS = ("wall", "cpu", "rss", "minor", "major")
PROBE = ("collections", "gc_ns", "functions", "span_ns")


def numbers(result, fields=FIELDS):
    row = [result[k] for k in fields]
    require(all(type(v) is int and v >= 0 for v in row), "invalid measure")
    return row


def trial(a, root):
    # Import the actual Qt Creator commands and build the required moc files once.
    unpack(root, a.archive)
    jobs, _ = f.group(root, "lua")
    require(tuple(job.source.stem for job in jobs) == f.CASES, "wrong Qt source list")
    selected = {}
    for key in a.cases:
        job, = (j for j in jobs if j.source.stem == key)
        out = root/key
        out.mkdir()
        selected[key] = replace(job, out=out)
    f.prepare(selected.values())
    defaults = p.defaults(p.TOOL)
    p.POLICIES.update(OPTIONS)
    doc = dict(format=1, jobs=a.jobs, names=a.cases, defaults=defaults,
               policies=a.policies, results=[], probe={})
    inputs = [p.digest(task.source.read_bytes()) for task in selected.values()]
    print("default", defaults, flush=True)
    baseline = {}
    for i in range(a.rounds):
        for policy in p.order(a.policies, i):
            measured = f.speed(selected, p.TOOL, policy, a.jobs)
            samples = measured["results"]
            rows = []
            for name in a.cases:
                record = samples[name]
                expected = baseline.setdefault(name, record["product"])
                require(record["product"] == expected, "different compiler output")
                rows.append(numbers(record))
            elapsed = measured["elapsed"]
            print(i+1, policy, "wall", round(elapsed/1e9,3),
                  "cpu", round(sum(r[1] for r in rows)/1e9,3),
                  "peak MiB", max(r[2] for r in rows)//1024, flush=True)
            doc["results"].append(dict(policy=policy, total_ns=elapsed, rows=rows))
    # Only the optional, untimed pass loads a GCC plugin. Check products again.
    if a.observe:
        plugin = p.build(root)
        for policy in a.policies:
            doc["probe"][policy] = []
            for key, job in selected.items():
                result = p.measure(job, p.TOOL, policy, plugin)
                require(baseline[key] == result["product"], "observer changed the output")
                doc["probe"][policy].append(numbers(result, PROBE))
    if a.capacity:
        from capacity import instrument
        doc["sampled"] = {
            k:instrument(selected, p.TOOL, k, a.jobs, baseline) for k in a.policies
        }
        print("sampled KiB, counts", doc["sampled"], flush=True)
    require(inputs == [p.digest(t.source.read_bytes()) for t in selected.values()],
            "input drift")
    return doc


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--jobs", type=int, choices=(1, 2, 4, 6, 12), default=4)
    cli.add_argument("--cases", nargs="+", required=True, choices=f.CASES)
    cli.add_argument("--policies", nargs="+", required=True, choices=tuple(OPTIONS))
    cli.add_argument("--rounds", type=int, choices=(1,2,4), default=2)
    cli.add_argument("--observe", action="store_true")
    cli.add_argument("--capacity", action="store_true",
                     help="sample aggregate cc1plus anonymous RSS in a separate run")
    a = cli.parse_args()
    require(not a.out.exists() and not a.out.is_symlink() and a.out.parent.is_dir()
            and len(set(a.cases)) == len(a.cases) >= a.jobs and a.policies[0] == "base"
            and len(set(a.policies)) == len(a.policies) >= 2, "invalid trial")
    with TemporaryDirectory(dir=a.out.parent) as temp:
        doc = trial(a, Path(temp).resolve())
    with a.out.open("x") as target:
        target.write(json.dumps(doc, sort_keys=True, separators=(",",":"))+"\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        tb, locations = exc.__traceback__, []
        while tb:
            name = Path(tb.tb_frame.f_code.co_filename).stem
            if name in ("headroom", "capacity", "pressure", "family", "creator", "driver", "observe"):
                locations.append(f"{name}@{tb.tb_lineno}")
            tb = tb.tb_next
        print(type(exc).__name__, *locations, file=sys.stderr)
        sys.exit(2)
