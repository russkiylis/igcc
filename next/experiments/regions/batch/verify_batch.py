#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify counts, timing order, paired summaries and provenance without a Qt tree."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import permutations
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
try:
    from verify_regions import fields, integer, load, need, validate
finally:
    sys.path.pop(0)

MODES = ("original", "unit", "shared")
ORDERS = tuple(permutations(MODES))
COUNTS = ("stat", "negative_stat", "read", "fstat", "bytes")


def order(i):
    return ORDERS[i % len(ORDERS)]


def scripts():
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in
            (HERE/"shared.py", HERE/"study.py", HERE/"verify_batch.py",
             ROOT/"store.py", ROOT/"direct.py", ROOT/"verify_regions.py")}


def summary(samples):
    times = [s["ns"] for s in samples]
    result = {"median_ns": {mode: median(t[mode] for t in times) for mode in MODES}}
    for base in ("original", "unit"):
        result["shared_over_" + base] = median(t["shared"]/t[base] for t in times)
        result["shared_faster_than_" + base] = sum(t["shared"] < t[base] for t in times)
    return result


def scenario(d, n, rounds):
    fields(d, ("units", "searches", "deps", "counts", "samples", "timing"), "workload")
    for key in ("units", "searches", "deps"):
        integer(d[key], key)
    need(d["units"] == n and d["deps"] >= 2*n, "wrong command count")
    counts = d["counts"]
    fields(counts, MODES, "modes")
    for c in counts.values():
        fields(c, COUNTS, "file operations")
        for key in COUNTS:
            integer(c[key], key)
        need(c["read"] == c["fstat"] <= c["stat"] - c["negative_stat"], "invalid read count")
    original, unit, shared = (counts[m] for m in MODES)
    need(original["stat"] == d["searches"] + d["deps"] + 2*n, "inconsistent reference calls")
    need(all(unit[k] == original[k] for k in ("read", "fstat", "bytes")), "changed per-unit reads")
    need(all(shared[k] <= unit[k] <= original[k] for k in COUNTS), "impossible sharing counts")
    need(type(d["samples"]) is list and len(d["samples"]) == rounds, "incomplete trial")
    for i, sample in enumerate(d["samples"]):
        fields(sample, ("order", "ns"), "sample")
        need(sample["order"] == list(order(i)), "unbalanced order")
        fields(sample["ns"], MODES, "timings")
        for t in sample["ns"].values():
            integer(t, "elapsed ns")
    expected = summary(d["samples"])
    need(d["timing"] == expected and all(type(d["timing"][k]) is type(v)
         for k, v in expected.items()), "wrong timing summary")


def verify(data, trial):
    fields(data, ("schema", "scope", "kind", "trial_sha256", "scripts", "relocated",
                  "rounds", "four", "three"), "report")
    integer(data["schema"], "schema")
    integer(data["rounds"], "rounds")
    integer(data["relocated"], "relocated", 0)
    need(data["schema"] == 1 and data["scope"] == "direct.inspect" and
         data["relocated"] in (0, 4), "unsupported scope or mixed relocation")
    need(data["scripts"] == scripts(), "changed experiment scripts")
    trial_data = load(trial, data["trial_sha256"])
    validate(trial_data)
    need(trial_data["direct"] and data["kind"] == trial_data["kind"], "different trial mode")
    rounds = data["rounds"]
    need(6 <= rounds <= 120 and rounds % 6 == 0, "incomplete permutations")
    scenario(data["four"], 4, rounds)
    scenario(data["three"], 3, rounds)
    for mode in MODES:
        need(all(data["four"]["counts"][mode][k] >= data["three"]["counts"][mode][k]
                 for k in COUNTS), "subset has more operations")
    need(all(data["four"][k] > data["three"][k] for k in ("searches", "deps")), "missing fourth unit")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("report", nargs="?", type=Path, default=HERE/"results/mac.json")
    cli.add_argument("--trial", type=Path, default=ROOT/"results/mac-direct.json")
    args = cli.parse_args()
    try:
        report = load(args.report)
        verify(report, args.trial)
        for key in ("four", "three"):
            print(key, report[key]["timing"])
    except (ValueError, OSError) as exc:
        cli.error(str(exc))
