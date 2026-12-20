#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay Qt object intervals separately from the elapsed time of the full build."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
import re
from statistics import median

from qt_build import compare, require, sha
from occupancy import measure


def intervals(src, name, doc):
    log = src/f"real-{name}.ninja_log"
    require(sha(log) == doc["logs"][".ninja_log"], "different Ninja log")
    objects = {}
    for line in log.read_text().splitlines()[1:]:
        start, end, _, output, _ = line.split("\t")
        if not output.endswith(".o"):
            continue
        require(output not in objects, "object rebuilt in timed run")
        objects[output] = [int(start), int(end)]
    return objects


def resource_usage(folder, label, doc):
    log = folder/f"real-{label}-build.time"
    require(sha(log) == doc["logs"]["-build.time"], "different GNU time record")
    text = log.read_text()
    command = f'ninja -C real-{label} -j{doc["jobs"]} {doc["target"]}'
    require(f'Command being timed: "{command}"' in text and "Exit status: 0" in text, command)

    def number(field):
        row, = re.findall(r"(?m)^\s*"+re.escape(field)+r": (\d+(?:\.\d+)?)$", text)
        return float(row)

    cpu = number("User time (seconds)") + number("System time (seconds)")
    peak = number("Maximum resident set size (kbytes)")
    require(cpu > 0 and peak > 0, "missing resource information")
    return round(cpu, 2), round(peak/1024, 1)


def summarize(cases, reports):
    require(set(cases) == set(reports), "compilers")
    keys = sorted(cases["gcc"])
    require(all(re.fullmatch(r"qt[\w]+/[\w./+-]+\.o", k) and ".." not in Path(k).parts for k in keys),
            "unexpected object path")
    reference = {}
    for label, report in reports.items():
        doc = json.loads(report.read_text())
        timing = doc["timing"]
        require(len(cases[label]) == timing["object_count"] and set(cases[label]) == set(keys),
                "different object sets")
        times = cases[label]
        require(all(len(t) == 2 and all(type(n) is int for n in t) for t in times.values()), "time format")
        if doc["target"] == "all":
            require(Counter(k.split("/")[0] for k in keys) == doc["plan"]["modules"], "modules")
        sweep = measure(times, doc["jobs"], round(1000*timing["seconds"]))
        require(sweep["total_object_ms"] == sum(timing["sum_object_ms"].values()), "different total")
        costs = {k: times[k][1]-times[k][0] for k in keys}
        require(sorted(([ms, key] for key, ms in costs.items()), reverse=True)[:10] == timing["slowest"],
                "different tail")
        if not reference:
            reference = costs
        cpu, peak = resource_usage(report.parent, label, doc)
        active = sweep["concurrent_ms"]
        print(label, "CPU s", cpu, "max RSS MiB", peak, "slots full %", round(100*active[-1]/sum(active), 2),
              "no object jobs s", active[0]/1000, "median job ms", median(costs.values()))
        if label == "igcc":
            top = sorted(keys, key=lambda k: (-reference[k], k))[:100]
            print("same 100 longest Debian compiles, summed job seconds",
                  *(sum(data[k] for k in top)/1000 for data in (reference, costs)))
            print("shorter / all", sum(costs[k] < reference[k] for k in keys), len(keys))
            for module in sorted(set(k.split("/")[0] for k in keys)):
                targets = [k for k in keys if k.startswith(module+"/")]
                print(module, len(targets), *(sum(data[k] for k in targets)/1000 for data in (reference, costs)))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--logs", type=Path, help="write a new interval report from raw Ninja logs")
    a = p.parse_args()
    reports = {label: f for label in ("gcc", "igcc", "clang")
               if (f := a.folder/f"real-{label}-summary.json").exists()}
    compare(list(reports.values()))
    output = a.folder/"intervals.json.gz"
    if a.logs:
        cases = {k: intervals(a.logs, k, json.loads(v.read_text())) for k, v in reports.items()}
        summarize(cases, reports)
        with output.open("xb") as f:
            f.write(gzip.compress(json.dumps(cases, separators=(",", ":"), sort_keys=True).encode(), mtime=0))
    else:
        summarize(json.loads(gzip.decompress(output.read_bytes())), reports)
