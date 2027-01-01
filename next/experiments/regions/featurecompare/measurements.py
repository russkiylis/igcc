#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the public timing rows. Original build products are checked inside the private runs."""
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
N = 47
D, F, P, ALL = "datestring-token", "filesystemwatcher-token", "permissions-token", "filesystemwatcher"
# Number of different objects vs the seed, followed by observed selective hits.
EVIDENCE = {D:(3,42), F:(1,46), P:(1,40), ALL:(0,47)}
CASES = {
    "featurepipeline": {2:[D], 12:[F, D, ALL]},
    "featurecompare": {2:[D, F], 12:[D, F, P, ALL]},
}


def need(ok):
    if not ok:
        raise ValueError("invalid timing record")


def numbers(values, width):
    need(type(values) is list and len(values) == width and
         all(type(v) is int and 0 <= v < 2**63 for v in values))


def check_row(row, compare, changed, hits):
    arms = ["gcc", "overlap", *(("ccache", "layered") if compare else ("serial",))]
    need(set(row) == {*arms, "detail"} | ({"fallback"} if compare else set()))
    for k in arms:
        numbers(row[k], 4)
        total, setup, lookup, restored = row[k]
        if k != "ccache":
            need(total > setup >= lookup)
            if k == "gcc":
                need(restored == lookup == 0)
            else:
                need(restored == hits and 0 < lookup and restored + changed <= N)
    numbers(row["detail"], 4)
    image, plan, lookup, gate = row["detail"]
    need(lookup == row["overlap"][2] and min(image, plan) > 0
         and max(image, plan, lookup) <= gate <= row["overlap"][1])
    if compare:
        need(row["ccache"][0] > 0 and row["ccache"][1:] == [0, hits, N-hits])
        numbers(row["fallback"], 3)
        need(row["fallback"] == [0, 0, N-hits])


def check(data, directory):
    compare = directory == "featurecompare"
    need(type(data) is list and [r["jobs"] for r in data] == [2,12])
    for sample in data:
        need(set(sample) == {"jobs", "pairs", "cases", "enroll_ns"} |
             ({"version", "cold", "warm"} if compare else set()))
        jobs = sample["jobs"]
        numbers([jobs, sample["pairs"], sample["enroll_ns"]], 3)
        need(sample["pairs"] == 2 and sample["enroll_ns"] > 0 and
             [c["edit"] for c in sample["cases"]] == CASES[directory][jobs])
        if compare:
            need(sample["version"] == "ccache version 4.11.2")
            for mode, counts in (("cold", [0,0,N]), ("warm", [N,0,0])):
                numbers(sample[mode], 4)
                need(sample[mode][0] > 0 and sample[mode][1:] == counts)
        for case in sample["cases"]:
            changed, hits = EVIDENCE[case["edit"]]
            need(set(case) == {"edit", "rows", "changed"} and type(case["rows"]) is list
                 and len(case["rows"]) == sample["pairs"]
                 and type(case["changed"]) is int and case["changed"] == changed)
            for row in case["rows"]:
                check_row(row, compare, changed, hits)


def seed():
    original = json.loads((HERE/"seed.json").read_bytes())
    need(set(original) == {"jobs","paths","groups","control_ns","seed_ns",
                           "index_ns","mix_ns","seal_ns"})
    numbers(list(original.values()), len(original))
    need(min(original.values()) > 0 and (original["jobs"], original["paths"],
         original["groups"]) == (12, 7533, 166))
    elapsed = sum(original[k] for k in ("seed_ns","seal_ns","mix_ns"))
    # The old index was an independent comparison, not an input to the new one.
    return original["control_ns"], elapsed


def table(directory):
    data = json.loads((HERE.parent/directory/"results.json").read_bytes())
    check(data, directory)
    arms = (["gcc", "ccache", "overlap", "layered"] if directory == "featurecompare"
            else ["gcc", "serial", "overlap"])
    print(directory, *arms, "seconds, paired speedups vs first two, setup ms")
    for sample in data:
        if directory == "featurecompare" and sample["jobs"] == 12:
            baseline, initial = seed()
            elapsed = initial + sample["enroll_ns"]
            print("12 jobs, GCC and selected recording path, extra seconds",
                  *(f"{v/1e9:.4f}" for v in (baseline, elapsed, elapsed-baseline)))
        for case in sample["cases"]:
            rows = case["rows"]
            times = [median(r[k][0] for r in rows)/1e9 for k in arms]
            ratios = [median(r[k][0]/r["overlap"][0] for r in rows) for k in arms[:2]]
            setup = [median(r[k][1] for r in rows)/1e6 for k in arms if k not in {"gcc", "ccache"}]
            print(sample["jobs"], case["edit"], *(f"{x:.3f}" for x in times),
                  *(f"{x:.3f}x" for x in ratios), *(f"{x:.1f}" for x in setup))


if __name__ == "__main__":
    for name in CASES:
        table(name)
