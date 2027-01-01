#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate overlapping setup without counting concurrent intervals twice."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median
import sys

from check_tools import HERE, canonical, digest, need, read
import verify_visits as visits
from run_mix import check

SIDES = ("gcc", "serial", "overlap")
FIELDS = {"name", "identity", "consumer", "changed", "orders", "rows", "hits", "receipt"}
TOP = {"format", "code", "anchor", "seed", "enroll_ns", "jobs", "pairs", "cases"}


def order(i):
    return list(SIDES if i % 2 == 0 else reversed(SIDES))


def code(checker, grouped, images):
    paths = [HERE/s for s in ("pipeline.py", "verify_pipeline.py", "check_tools.py", "images.cc")]
    return digest(canonical([visits.code(checker, grouped), digest(read(images)[0]),
                             [digest(read(f)[0]) for f in paths]]))


def case(item, pairs, seed):
    need(set(item) == FIELDS and item["orders"] == [order(i) for i in range(pairs)]
         and type(item["rows"]) is list and len(item["rows"]) == pairs, "invalid order")
    # Both cache arms are required to agree with the same independent replay.
    proof = dict(receipt=item["receipt"], hits=item["hits"])
    rows = []
    for trial in item["rows"]:
        need(set(trial) == set(SIDES), "partial trial")
        row = dict(trial["overlap"])
        gate, plan, image = [row.pop(k) for k in ("gate_ns", "plan_ns", "image_ns")]
        need(all(visits.count(v) and v > 0 for v in (gate, plan, image))
             and max(image, plan, row["lookup_ns"]) <= gate <= row["setup_ns"]
             and row["stage"] == "overlap" and trial["serial"]["stage"] == "serial",
             "invalid overlap")
        rows.append(dict(gcc=trial["gcc"], one=dict(trial["serial"], stage="one"),
                         two=dict(row, stage="two")))
    common = {k:item[k] for k in ("name", "identity", "consumer", "changed")}
    visits.case(dict(**common, rows=rows, refs=dict(one=proof, two=proof),
                     orders=[visits.order(i) for i in range(pairs)]), pairs, seed)


def validate(data, raw, a):
    need(set(data) == TOP and type(data["format"]) is int and data["format"] == 1
         and data["seed"] == digest(raw) == a.seed and check.HASH(data["anchor"])
         and visits.count(data["jobs"], 12) and data["jobs"] == a.jobs >= 2
         and visits.count(data["pairs"]) and data["pairs"] == a.pairs and a.pairs in (1, 2, 4)
         and visits.count(data["enroll_ns"]) and data["enroll_ns"] > 0
         and data["code"] == code(a.checker, a.group_checker, a.images)
         and type(data["cases"]) is list and a.edits and len(a.edits) == len(set(a.edits))
         and [x["name"] for x in data["cases"]] == a.edits, "invalid experiment")
    seed = json.loads(raw)
    check.check(seed, a.checker, a.group_checker, [r["name"] for r in seed["cases"]],
                seed["pairs"], seed["jobs"])
    need(seed["mix"] != data["anchor"], "missing expansion")
    for item in data["cases"]:
        case(item, a.pairs, seed)


def stats(item):
    rows = item["rows"]
    def ms(side, key):
        return round(median(r[side][key] for r in rows)/1e6, 3)
    return dict(hits=item["hits"], changed=item["changed"],
                total_ms=[ms(s, "total_ns") for s in SIDES],
                setup_ms=[ms(s, "setup_ns") for s in SIDES[1:]],
                steps_ms=[ms("overlap", k+"_ns") for k in ("image", "plan", "lookup", "gate")],
                speedup=round(median(r["gcc"]["total_ns"]/r["overlap"]["total_ns"]
                                     for r in rows), 5))


def main():
    cli = ArgumentParser(description=__doc__)
    for field in ("report", "parent", "checker", "group_checker", "images"):
        cli.add_argument(field, type=Path)
    cli.add_argument("--seed", required=True)
    cli.add_argument("--jobs", type=int, required=True)
    cli.add_argument("--pairs", type=int, required=True)
    cli.add_argument("--edits", nargs="+", choices=visits.EDITS, required=True)
    a = cli.parse_args()
    data = json.loads(read(a.report)[0])
    validate(data, read(a.parent)[0], a)
    for item in data["cases"]:
        print(item["name"], stats(item))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("pipeline report rejected")
