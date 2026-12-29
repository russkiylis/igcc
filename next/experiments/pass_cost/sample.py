#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Find CPU hotspots in the lab compiler. Only compile the pinned public sample sources."""
from argparse import ArgumentParser
from bisect import bisect_right
from collections import Counter
from dataclasses import replace
import gzip
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from observe import HERE, LIVE, TOOL, build, compiler, digest, focus, jobs, prefixes, require, run

CASES = ("main", "findkeyoperation", "getoperation", "rmdeviceoperation", "addkitoperation",
         "lexer", "messagemanager", "settings")
EARLY = "before_ipa"
LATE = "from_ipa"
MARKER = b"igcc-sample "
LIMIT = 1 << 31


class Map:
    def __init__(self, table):
        # Keep sized compiler text and weak definitions only. Same-address aliases
        # resolve to the longest range, then the last name in lexical order.
        bounds = {}
        for line in table.splitlines():
            fields = line.split(None, 3)
            if len(fields) != 4 or fields[2] not in ("T", "t", "W", "w"):
                continue
            a, n = int(fields[0],16), int(fields[1],16)
            if not n:
                continue
            name = re.sub(r"\.llvm\.[0-9]+", "", fields[3])
            name = re.sub(r" \[clone \.cold(?:\.\d+)?\]$", "", name)
            if len(name) > 240:
                name = name[:215]+"...#"+digest(name.encode())[:16]
            bounds[a] = max(bounds.get(a,(0,"")), (a+n,name))
        self.start = sorted(bounds)
        self.ranges = [bounds[p] for p in self.start]

    def symbol(self, offset):
        if not offset:
            return "<outside compiler text>"
        n = bisect_right(self.start,offset)-1
        if n < 0 or offset >= self.ranges[n][0]:
            return "<unassigned>"
        return self.ranges[n][1]


def symbols(folder, profile):
    name = Path(run([LIVE,"-print-prog-name=cc1plus"], folder).stdout.decode().strip())
    require(digest(name.read_bytes()) == profile["cc1plus"],"compiler changed")
    r = run(["nm","-n","-S","-C","--defined-only",name],folder)
    r.check_returncode()
    table = Map(r.stdout.decode())
    require(len(table.start) > 10000,"expected a full set of compiler symbols")
    return table


def parse(result, child, table):
    lines = result.diagnostics.splitlines(keepends=True)
    samples, = [line for line in lines if line.startswith(MARKER)]
    result.diagnostics = b"".join(line for line in lines if line is not samples)
    header, mode, interval, total, *offsets = samples.split()
    require(header == MARKER.strip() and int(mode) == int(child) and 1001 <= int(interval) <= 1443
            and 0 < int(total) == len(offsets) < 131072, "sample header")
    phases = {EARLY:Counter(),LATE:Counter()}
    for text in offsets:
        word = int(text,16)
        require(0 <= word < 2*LIMIT, "sample range")
        phases[LATE if word & LIMIT else EARLY][table.symbol(word & (LIMIT-1))] += 1
    return dict(phase=phases, interval=int(interval), total=int(total), child=int(mode))


def rank(key, item, limit=6):
    for child in (0,1):
        for phase in (EARLY,LATE):
            freq = Counter()
            for rec in item["series"]:
                if rec["child"] == child:
                    freq.update(rec["phase"][phase])
            print(key, "child" if child else "ordinary", phase, sum(freq.values()),
                  [(name.split("(")[0][:34], count) for name,count in freq.most_common(limit)], flush=True)


def measure(job, n, plugin, table):
    require(not any(f.startswith(("-g","-fplugin")) and f != "-g0" for f in job.flags),
            "use ordinary no-debug jobs for this profile")
    instrumented = replace(job, flags=[*job.flags, "-fplugin="+str(plugin)])
    base = job.direct(TOOL).success()
    require(not base.diagnostics and b".gch" not in base.deps, "not a clean control")
    record = dict(source=digest(job.source.read_bytes()), cut=job.cut, product=base.signatures(), series=[])
    with focus.SingleFile(instrumented, LIVE) as parent:
        require(not parent.prefix_diagnostics, "prefix unexpectedly emitted a diagnostic")
        for i in range(n):
            for child in ((False,True) if i%2==0 else (True,False)):
                # The child restores its original assembly offset and expects
                # that file intact. Direct invocations write only .o and .d.
                result = parent.compile() if child else instrumented.direct(LIVE)
                require(result.status == 0 and result.obj and result.deps,
                        ("failed sampling run",result.status,result.diagnostics[:250]))
                row = parse(result, child, table)
                result.check(base)
                row["product"] = result.signatures()
                record["series"].append(row)
    return record


def collect(root, opt):
    plugin = build(root,"sample")
    compiler_id = compiler(LIVE)
    table = symbols(root,compiler_id)
    report = dict(format=1, engine=compiler_id, release=compiler(TOOL),
                  inputs={k:digest((HERE/k).read_bytes()) for k in ("observe.py","sample.py","sample.cc")},
                  plugin=digest(plugin.read_bytes()), archive=prefixes.ARCHIVE_SHA, repeat=opt.repeat,
                  symbols=len(table.start), cases={})
    for key, job in jobs(root, opt.archive, None, opt.cases):
        print("collecting", key,flush=True)
        record = measure(job,opt.repeat,plugin,table)
        report["cases"][key] = record
        rank(key,record)
    require(set(report["cases"]) == set(opt.cases), "missing compiler input")
    return report


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--cases", nargs="+", choices=CASES, default=["main"])
    cli.add_argument("--repeat", type=int, default=2)
    opts = cli.parse_args()
    require(0 < opts.repeat <= 64 and len(opts.cases) == len(set(opts.cases))
            and not opts.output.exists(), "repeat count, duplicate input or existing output")
    with TemporaryDirectory() as tmp:
        doc = collect(Path(tmp).resolve(), opts)
    with opts.output.open("xb") as f:
        f.write(gzip.compress((json.dumps(doc, sort_keys=True, separators=(",",":"))+"\n").encode(),mtime=0))
