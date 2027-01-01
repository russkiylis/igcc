#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recompute the mixed-edit measurements from a private run. Only print aggregate data."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median
import sys

from mixindex import HERE, canonical, digest, fast, groups, need, read, selective
import verify_index as old

SIDES = ("gcc", "index", "mix")
EDITS = ("mixed", "flag", "touch-body")
EDGES = 47
TOP = {"format", "code", "identity", "generation", "index", "mix", "paths", "groups",
       "jobs", "pairs", "seed", "control", "seal_ns", "index_ns", "mix_ns", "cases"}
CASE = {"name", "identity", "expected", "hits", "orders", "rows", "consumer", "changed"}
HASH = old.old.fingerprint


def code(checker, grouped):
    files = [HERE/name for name in ("mixindex.py", "run_mix.py", "verify_mix.py")]
    files += [Path(selective.__file__), selective.REGIONS/"featurepaths/paths.py",
              groups.HERE/"groups.py", groups.HERE/"groups.cc"]
    files += [selective.REGIONS/"featureimpact/native"/name for name in ("audit.py", "members.py")]
    return digest(canonical([old.old.measurement(), old.source(checker), digest(read(grouped)[0]),
                             [digest(read(f)[0]) for f in files]]))


def output(name):
    return digest(b"event 1 token 29\n" if name == "flag" else b"event 1 token 36\n")


def order(i):
    return list(SIDES if i % 2 == 0 else reversed(SIDES))


def check(data, checker, grouped, names, pairs, jobs):
    need(type(data) is dict and set(data) == TOP and type(data["format"]) is int
         and data["format"] == 1 and data["code"] == code(checker, grouped)
         and all(HASH(data[k]) for k in ("identity", "generation", "index", "mix"))
         and data["index"] != data["mix"], "wrong run")
    need(old.count(data["pairs"]) and data["pairs"] == pairs and pairs in (1, 2, 4)
         and old.count(data["jobs"]) and data["jobs"] == jobs and 1 <= jobs <= 12
         and old.count(data["paths"]) and old.count(data["groups"])
         and 1 <= data["groups"] <= 32768 and data["groups"] < data["paths"] <= 262145
         and all(old.count(data[k]) and data[k] for k in ("seal_ns", "index_ns", "mix_ns")),
         "invalid configuration")
    for s in ("seed", "control"):
        old.old.step(data[s], EDGES)
        need(data[s]["stage"] == s and data[s]["outputs"] == data["control"]["outputs"]
             and data[s]["link_deps"] == data["control"]["link_deps"], "invalid seed")
    need(type(names) is list and names and len(names) == len(set(names))
         and set(names) <= set(EDITS) and type(data["cases"]) is list
         and [case["name"] for case in data["cases"]] == names, "case selection")
    for case in data["cases"]:
        name = case["name"]
        need(set(case) == CASE and HASH(case["identity"]) and HASH(case["expected"])
             and (case["identity"] == data["identity"]) == (name == "flag")
             and case["consumer"] == output(name)
             and old.count(case["changed"], EDGES) and case["changed"] > 0
             and old.count(case["hits"], EDGES) and 0 < case["hits"] < EDGES
             and case["hits"] + case["changed"] <= EDGES
             and case["orders"] == [order(i) for i in range(pairs)]
             and type(case["rows"]) is list and len(case["rows"]) == pairs,
             "missing check or edit")
        outputs = set()
        for rows in case["rows"]:
            need(type(rows) is dict and set(rows) == set(SIDES), "incomplete round")
            for side in SIDES:
                row = rows[side]
                need(row["stage"] == side and row["link_deps"] == data["control"]["link_deps"],
                     "stage mismatch")
                outputs.add(row["outputs"])
                if side == "gcc":
                    old.old.step(row, EDGES)
                    continue
                reduced = dict(row)
                hit_id = reduced.pop("receipt")
                old.check_index(reduced, EDGES)
                keep = side == "mix" or name == "flag"
                need(row["attempted"] and row["hits"] == (case["hits"] if keep else 0)
                     and hit_id == (case["expected"] if keep else old.receipt({})),
                     "different restores")
        need(len(outputs) == 1 and data["control"]["outputs"] not in outputs,
             "wrong or invariant outputs")


def stats(case):
    def ms(side, key):
        return round(median(r[side][key] for r in case["rows"])/1e6, 3)
    return dict(hits=case["hits"], changed=case["changed"],
                total_ms=[ms(s, "total_ns") for s in SIDES],
                lookup_ms=[ms(s, "lookup_ns") for s in SIDES[1:]],
                speedup=round(median(r["gcc"]["total_ns"]/r["mix"]["total_ns"]
                                     for r in case["rows"]), 5))


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("path", type=Path)
    cli.add_argument("checker", type=Path)
    cli.add_argument("grouped", type=Path)
    cli.add_argument("--edits", nargs="+", choices=EDITS, required=True)
    cli.add_argument("--pairs", type=int, required=True)
    cli.add_argument("--jobs", type=int, required=True)
    a = cli.parse_args()
    data = json.loads(read(a.path)[0])
    check(data, a.checker, a.grouped, a.edits, a.pairs, a.jobs)
    for case in data["cases"]:
        print(case["name"], stats(case))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("mixed report rejected")
