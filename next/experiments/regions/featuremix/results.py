#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the published timing counters and recalculate the paired medians."""
import json
from pathlib import Path
from statistics import median

from verify_mix import EDGES, SIDES, need, old

EXPECTED = {"mixed":(3, 0, 40), "flag":(2, 41, 41), "touch-body":(1, 0, 46)}


def summarize(item, sides, hits, pairs):
    rows = item["rows"]
    need(type(rows) is list and len(rows) == pairs and len(hits) == len(sides), "incomplete run")
    for row in rows:
        need(set(row) == set(sides), "incomplete timings")
        for side, wanted in zip(sides, hits, strict=True):
            values = row[side]
            total, setup, lookup, found = values
            need(all(old.count(x) for x in values) and total > setup >= lookup
                 and found == wanted <= EDGES-item["changed"]
                 and (side == "gcc") == (lookup == 0), "bad timing or coverage")
    medians = [round(median(r[s][0] for r in rows)/1e9, 3) for s in sides]
    ratios = [r[sides[0]][0]/r[sides[-1]][0] for r in rows]
    return medians, round(median(ratios), 5)


def main():
    data = json.loads(Path(__file__).with_name("results.json").read_bytes())
    need([x["jobs"] for x in data] == [2, 12], "job counts")
    for run in data:
        need(run["pairs"] == 2 and run["paths"] == 7533 and run["groups"] == 166
             and all(old.count(run[k]) and run[k] > 0 for k in
                     ("control_ns", "seed_ns", "seal_ns", "index_ns", "mix_ns")), "bad seed")
        cost = run["seed_ns"]+run["seal_ns"]+run["mix_ns"]-run["control_ns"]
        print("jobs", run["jobs"], "extra preparation seconds", round(cost/1e9, 3))
        names = [k["edit"] for k in run["cases"]]
        need(names == (["mixed"] if run["jobs"] == 2 else list(EXPECTED)), "unexpected cases")
        for item in run["cases"]:
            changed, index, mix = EXPECTED[item["edit"]]
            need(item["changed"] == changed, "changed object count")
            print(item["edit"], *summarize(item, SIDES, (0, index, mix), run["pairs"]))


if __name__ == "__main__":
    main()
