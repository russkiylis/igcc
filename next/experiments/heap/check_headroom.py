#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the timings and optional independent GC observations before reporting speed."""
import json
from pathlib import Path
from statistics import median

import headroom as h
from headroom import require

HERE = Path(__file__).resolve().parent
DISCOVERY = "settings utils action qtcprocess qt fetch core messagemanager".split()
HELD_OUT = "gui hook install macro texteditor translate".split()
POLICIES = ["base", "heap768", "heap1536"]


def check_arms(rows, policies, names, jobs):
    groups = {k:[] for k in policies}
    require(type(rows) is list, "no measurements")
    require(len(rows) == 2*len(groups), "wrong number of arms")
    for arm, label in zip(rows, policies+policies[::-1], strict=True):
        require(set(arm) == {"total_ns", "rows", "policy"} and arm["policy"] == label
                and type(arm["total_ns"]) is int and 0 < arm["total_ns"] < 2**63
                and type(arm["rows"]) is list and len(arm["rows"]) == len(names), "arm")
        total = arm["total_ns"]
        for row in arm["rows"]:
            require(type(row) is list and len(row) == len(h.FIELDS)
                    and all(type(x) is int and 0 <= x < 2**63 for x in row)
                    and min(row[:3]) > 0 and row[0] <= total, "timings")
        require(sum(row[0] for row in arm["rows"]) <= jobs*total, "too many jobs")
        groups[label].append(arm)
    return groups


def check_samples(samples, policies, names):
    require(type(samples) is dict and set(samples) == set(policies), "RSS policies")
    for pair in samples.values():
        require(type(pair) is list and len(pair) == 2
                and all(type(v) is int and 0 < v < 2**63 for v in pair)
                and pair[1] >= 2*len(names), "RSS samples")


def check(data, names, observe, *, parallel=False):
    columns = {"format", "jobs", "names", "defaults", "policies", "results", "probe"}
    if parallel:
        columns.add("sampled")
    policies = ["base","heap1536"] if parallel else POLICIES
    require(set(data) == columns
            and type(data["format"]) is int and data["format"] == 1
            and type(data["jobs"]) is int and data["jobs"] == (12 if parallel else 4)
            and data["defaults"] == {"heapsize":262144, "expand":100}
            and data["names"] == names and data["policies"] == policies
            and type(data["results"]) is list and type(data["probe"]) is dict, "wrong run")
    groups = check_arms(data["results"], policies, names, data["jobs"])
    probe = data["probe"]
    require(set(probe) == (set(groups) if observe else set()), "unexpected counters")
    for sample in probe.values():
        require(type(sample) is list and len(sample) == len(names), "probe cases")
        for row, base in zip(sample, probe["base"], strict=True):
            require(type(row) is list and len(row) == len(h.PROBE)
                    and all(type(v) is int and 0 <= v < 2**63 for v in row)
                    and (row[0] > 0) == (row[1] > 0) and row[1] < row[3]
                    and row[2] == base[2] > 0, "invalid separate observation")
    if parallel:
        check_samples(data["sampled"], policies, names)
    return groups


def report(n, names, observe):
    data = json.loads((HERE/f"headroom-{n}.json").read_bytes())
    groups = check(data, names, observe, parallel=n==3)
    for key, arms in groups.items():
        elapsed = median(a["total_ns"] for a in arms)
        cpu = median(sum(r[1] for r in a["rows"]) for a in arms)
        peak = max(r[2] for a in arms for r in a["rows"])
        print(n, key, f"{elapsed/1e9:.3f} s wall, {cpu/1e9:.3f} s CPU, {peak//1024} MiB")
        if n == 3:
            kib, count = data["sampled"][key]
            print(f"  separate sampled anonymous RSS {kib/1024**2:.3f} GiB, {count} observations")
        if observe:
            print("  separate observations", sum(r[0] for r in data["probe"][key]),
                  "collections,", round(sum(r[1] for r in data["probe"][key])/1e6), "ms")
    for i, name in enumerate(names):
        print(name, *(f"{median(a['rows'][i][1] for a in arms)/1e9:.3f}" for arms in groups.values()))


if __name__ == "__main__":
    require(sorted(DISCOVERY+HELD_OUT) == list(h.f.CASES), "overlap or missing files")
    report(1, DISCOVERY, False)
    report(2, HELD_OUT, True)
    report(3, DISCOVERY+HELD_OUT, False)
