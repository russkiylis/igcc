#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate negative field predictions against the original lookup on a portable Qt subset."""
import argparse
from pathlib import Path

import fields
from observe import load, run_pair
from count import HERE, quick, require

SIGNAL = b"igcc-filter-v1 "
COLUMNS = "calls steps found misses skipped wrong eligible eligible_steps type_misses type_steps".split()


def parse(data):
    lines = data.splitlines(keepends=True)
    line, = [s for s in lines if s.startswith(SIGNAL)]
    values = [int(x) for x in line[len(SIGNAL):].split()]
    require(len(values) == len(COLUMNS), "unexpected columns")
    return dict(zip(COLUMNS, values)), b"".join(s for s in lines if s != line)


def check_build(control, other, variant):
    require(control["variant"] == "control" and other["variant"] == variant, "wrong compiler")
    require(control["cc1plus"] == control["base"]["build/gcc/cc1plus"]
            and other["cc1plus"] != control["cc1plus"], "compiler identity")
    for k in ("jobs", "manifest"):
        require(other[k] == control[k], k)
    require(all(other["base"][k] == v for k, v in control["base"].items()), "base mismatch")
    hashes = {"filter": quick.digest(HERE / "filter.patch")}
    if variant == "shadow":
        hashes["shadow"] = quick.digest(HERE / "shadow.patch")
    require(other["layers"] == hashes and other["patch"] == hashes[variant], "patch mismatch")


def validate(stats):
    require(set(stats) == set(COLUMNS) and all(type(n) is int and n >= 0 for n in stats.values()),
            "invalid counters")
    require(stats["wrong"] == 0, "predicted absent field was found")
    require(stats["found"] + stats["misses"] <= stats["calls"], "hit count")
    for key, subset, proposed, typed in (("calls", "eligible", "misses", "type_misses"),
                                         ("steps", "eligible_steps", "skipped", "type_steps")):
        require(stats[typed] <= stats[proposed] <= stats[subset] <= stats[key],
                "inconsistent prediction counts")
    require(12 * stats["misses"] <= stats["skipped"] and 12 * stats["type_misses"] <= stats["type_steps"],
            "too few visits for misses")


def verify(data):
    original, earlier = load(HERE / "result.json"), load(HERE / "fields.json")
    fields.verify(earlier, original)
    require(data["control"] == original["builds"]["control"], "wrong reference build")
    check_build(data["control"], data["shadow"], "shadow")
    require(data["archive_sha256"] == load(quick.BASE / "quick.json")["archive_sha256"], "not the Qt archive")
    require(data["rows"].keys() == earlier["rows"].keys(), "different cases")
    for name, row in data["rows"].items():
        baseline = earlier["rows"][name]
        require(row["control"] == row["shadow"] == baseline["control"], "changed object")
        validate(row["counters"])
        for key in ("calls", "steps", "found"):
            require(row["counters"][key] == sum(bucket[key] for bucket in baseline["counters"]),
                    "independent counter mismatch " + name + " " + key)
    totals = {k: sum(r["counters"][k] for r in data["rows"].values()) for k in COLUMNS}
    validate(totals)
    return totals


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("result", type=Path)
    ap.add_argument("--run", type=Path)
    ap.add_argument("--archive", type=Path)
    args = ap.parse_args()
    if args.run:
        require(args.archive, "missing --archive")
        run_pair(args, "shadow", "IGCC_FILTER_STATS", check_build, parse)
    print(verify(load(args.result)))
