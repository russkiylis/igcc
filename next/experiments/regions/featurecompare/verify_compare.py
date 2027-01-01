#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the three arms, independent ccache generations and observed program outputs."""
from argparse import ArgumentParser
import json
from pathlib import Path
import re
from statistics import median
import sys

import ccache_arm as cc
from ccache_arm import HERE, canonical, digest, need, read
import verify_pipeline as pipeline
from verify_pipeline import visits, check

SIDES = ("gcc", "ccache", "overlap")
FIELDS = {"stage", "edges", "total_ns", "setup_ns", "ninja_ns", "counters",
          "hits", "compiled", "noop", "outputs", "link_deps"}
TOP = pipeline.TOP | {"layered", "cache", "settings", "version", "cold", "warm"}
n = check.EDGES
count = visits.count


def order(i, layered=False):
    sides = (*SIDES, "layered") if layered else SIDES
    k = (i//2) % len(sides)
    rotated = sides[k:] + sides[:k]
    return list(rotated if i%2 == 0 else reversed(rotated))


def code(a):
    local = [HERE/k for k in ("compare.py", "ccache_arm.py", "launcher.c", "verify_compare.py")]
    images = [HERE.parents[2]/"launch"/"client.c", a.launcher, cc.CCACHE.resolve(strict=True)]
    return digest(canonical([pipeline.code(a.checker, a.group_checker, a.images),
                             [digest(read(f)[0]) for f in local + images]]))


def counters(row, control):
    need(set(row) == FIELDS and row["stage"] == "ccache" and row["noop"] is True
         and check.HASH(row["outputs"]) and row["link_deps"] == control["link_deps"]
         and all(count(row[k]) for k in ("edges", "total_ns", "setup_ns", "ninja_ns", "hits", "compiled"))
         and row["edges"] == n and row["setup_ns"] == 0 and row["total_ns"] == row["ninja_ns"] > 0,
         "invalid ccache step")
    values = row["counters"]
    need(type(values) is list and len(values) == len(cc.KEYS)
         and all(count(v, n) for v in values) and sum(values) == n
         and sum(values[:2]) == row["hits"] and values[2] == row["compiled"],
         "missing ccache actions")


def controls(data, control):
    for key, hits in (("cold", 0), ("warm", n)):
        row = data[key]
        counters(row, control)
        need(row["hits"] == hits and row["outputs"] == control["outputs"], "bad ccache seed")


def selective(row, item, layered):
    row = dict(row)
    gate, plan, image = [row.pop(k) for k in ("gate_ns", "plan_ns", "image_ns")]
    receipt = row.pop("receipt")
    if layered:
        counts = row.pop("counters")
        need(type(counts) is list and len(counts) == 3 and all(count(v, n) for v in counts)
             and sum(counts) == row["compiled"] and counts[2] >= item["changed"],
             "incorrect secondary cache accounting")
    check.old.check_index(row, n)
    need(all(count(x) and x > 0 for x in (gate, plan, image))
         and max(image, plan, row["lookup_ns"]) <= gate <= row["setup_ns"]
         and row["attempted"] and receipt == item["receipt"] and row["hits"] == item["hits"],
         "invalid reuse")


def case(item, pairs, seed, layered=False):
    sides = order(0, layered)
    name = item["name"]
    token = name.endswith("-token")
    control = seed["control"]
    need(set(item) == pipeline.FIELDS and name in visits.EDITS
         and item["orders"] == [order(i, layered) for i in range(pairs)]
         and type(item["rows"]) is list and len(item["rows"]) == pairs
         and check.HASH(item["receipt"]) and check.HASH(item["identity"])
         and (item["identity"] != seed["identity"]) == token
         and item["consumer"] == visits.consumer(name) and count(item["changed"], n)
         and (not token or item["changed"] > 0)
         and count(item["hits"], n) and 0 < item["hits"] <= n-item["changed"], "invalid case")
    outputs = set()
    for trial in item["rows"]:
        need(set(trial) == set(sides), "partial trial")
        for side in sides:
            need(trial[side]["stage"] == side and trial[side]["link_deps"] == control["link_deps"],
                 "different graph")
            outputs.add(trial[side]["outputs"])
        check.old.old.step(trial["gcc"], n)
        counters(trial["ccache"], control)
        need(trial["ccache"]["compiled"] >= item["changed"], "impossible ccache hit")
        selective(trial["overlap"], item, False)
        if layered:
            selective(trial["layered"], item, True)
    need(len(outputs) == 1 and (not item["changed"] or control["outputs"] not in outputs),
         "wrong products")


def validate(data, raw, a):
    need(set(data) == TOP and type(data["format"]) is int and data["format"] == 1
         and data["seed"] == digest(raw) == a.seed and data["layered"] is a.layered
         and all(check.HASH(data[k]) for k in ("anchor", "cache", "settings"))
         and re.fullmatch(r"ccache version [0-9]+(?:[.][0-9]+)+", data["version"])
         and count(data["jobs"], 12) and data["jobs"] == a.jobs >= 2
         and count(data["pairs"]) and data["pairs"] == a.pairs and a.pairs in (1, 2, 6)
         and count(data["enroll_ns"]) and data["enroll_ns"] > 0 and data["code"] == code(a)
         and type(data["cases"]) is list and a.edits and len(a.edits) == len(set(a.edits))
         and [x["name"] for x in data["cases"]] == a.edits, "invalid experiment")
    seed = json.loads(raw)
    check.check(seed, a.checker, a.group_checker, [r["name"] for r in seed["cases"]],
                seed["pairs"], seed["jobs"])
    need(seed["mix"] != data["anchor"], "missing expansion")
    controls(data, seed["control"])
    for item in data["cases"]:
        case(item, a.pairs, seed, a.layered)


def stats(item, layered=False):
    rows = item["rows"]
    def ratio(s):
        return round(median(r[s]["total_ns"]/r["overlap"]["total_ns"] for r in rows), 5)
    result = dict(hits=item["hits"], changed=item["changed"],
                ccache=[r["ccache"]["counters"] for r in rows],
                total_ms=[round(median(r[s]["total_ns"] for r in rows)/1e6, 3) for s in order(0, layered)],
                speedup=ratio("gcc"), vs_ccache=ratio("ccache"))
    if layered:
        result["fallback"] = [r["layered"]["counters"] for r in rows]
    return result


def main():
    cli = ArgumentParser(description=__doc__)
    for field in ("report", "parent", "checker", "group_checker", "images", "launcher"):
        cli.add_argument(field, type=Path)
    cli.add_argument("--seed", required=True)
    cli.add_argument("--jobs", type=int, required=True)
    cli.add_argument("--pairs", type=int, required=True)
    cli.add_argument("--layered", action="store_true")
    cli.add_argument("--edits", nargs="+", choices=visits.EDITS, required=True)
    a = cli.parse_args()
    data = json.loads(read(a.report)[0])
    validate(data, read(a.parent)[0], a)
    for item in data["cases"]:
        print(item["name"], stats(item, a.layered))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("comparison rejected")
