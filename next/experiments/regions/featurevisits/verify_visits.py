#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the complete linked graph, paired timings and independent hit receipts."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median
import sys

from repeated import HERE, POLICY, canonical, digest, need, read
from run_mix import check

FLAGS = ("datestring", "filesystemwatcher", "permissions")
EDITS = FLAGS + tuple(k+"-token" for k in FLAGS)
SIDES = ("gcc", "one", "two")
TOP = {"format", "policy", "code", "seed", "anchor", "jobs", "pairs", "extension_ns",
       "keys", "extra", "cases"}
FIELDS = {"name", "identity", "refs", "consumer", "changed", "orders", "rows"}
count = check.old.count


def key(name):
    need(name in EDITS, "unknown edit")
    return ("QT_FEATURE_"+name.removesuffix("-token")).encode()


def consumer(name):
    return check.output("mixed" if name.endswith("-token") else "flag")


def code(checker, grouped):
    paths = [HERE/name for name in ("repeated.py", "trial_visits.py", "verify_visits.py")]
    return digest(canonical([check.code(checker, grouped), [digest(read(p)[0]) for p in paths]]))


def order(i):
    return list(SIDES if i % 2 == 0 else reversed(SIDES))


def case(item, pairs, seed):
    n = check.EDGES
    name = item["name"]
    token = name.endswith("-token")
    need(set(item) == FIELDS and name in EDITS and check.HASH(item["identity"])
         and (item["identity"] != seed["identity"]) == token
         and item["consumer"] == consumer(name) and count(item["changed"], n)
         and (not token or item["changed"] > 0)
         and type(item["rows"]) is list and len(item["rows"]) == pairs
         and item["orders"] == [order(i) for i in range(pairs)], "missing round or edit")
    refs = item["refs"]
    need(set(refs) == {"one", "two"} and all(set(v) == {"hits", "receipt"}
         and count(v["hits"], n) and check.HASH(v["receipt"]) for v in refs.values())
         and 0 < refs["one"]["hits"] <= refs["two"]["hits"] <= n-item["changed"]
         and (refs["one"]["hits"] == refs["two"]["hits"]) ==
         (refs["one"]["receipt"] == refs["two"]["receipt"]), "inconsistent evidence")
    outputs = set()
    for rows in item["rows"]:
        need(set(rows) == set(SIDES), "incomplete round")
        for side in SIDES:
            row = dict(rows[side])
            need(row["stage"] == side and row["link_deps"] == seed["control"]["link_deps"],
                 "wrong action")
            outputs.add(row["outputs"])
            if side == "gcc":
                check.old.old.step(row, n)
            else:
                receipt = row.pop("receipt")
                check.old.check_index(row, n)
                need(row["attempted"] and row["hits"] == refs[side]["hits"]
                     and receipt == refs[side]["receipt"], "incorrect cache decision")
    need(len(outputs) == 1 and (not item["changed"] or seed["control"]["outputs"] not in outputs),
         "wrong build products")


def validate(data, raw, seal, checker, grouped, names, jobs, pairs):
    need(set(data) == TOP and type(data["format"]) is int and data["format"] == 1
         and data["policy"] == POLICY and data["seed"] == seal == digest(raw)
         and data["code"] == code(checker, grouped) and check.HASH(data["anchor"])
         and count(data["jobs"], 12) and data["jobs"] == jobs and jobs >= 1
         and count(data["pairs"]) and data["pairs"] == pairs and pairs in (1, 2, 4)
         and count(data["extension_ns"]) and data["extension_ns"] > 0
         and count(data["keys"]) and count(data["extra"])
         and 0 < data["keys"] <= data["extra"] <= data["keys"]*check.EDGES,
         "invalid extension")
    seed = json.loads(raw)
    check.check(seed, checker, grouped, [x["name"] for x in seed["cases"]], seed["pairs"], seed["jobs"])
    need(data["anchor"] != seed["mix"] and type(data["cases"]) is list
         and names and [r["name"] for r in data["cases"]] == names
         and len(set(names)) == len(names), "missing cases")
    for item in data["cases"]:
        case(item, pairs, seed)


def stats(item):
    def ms(side, name):
        return round(median(r[side][name] for r in item["rows"])/1e6, 3)
    return dict(hits=[item["refs"][s]["hits"] for s in SIDES[1:]], changed=item["changed"],
                total_ms=[ms(s, "total_ns") for s in SIDES],
                lookup_ms=[ms(s, "lookup_ns") for s in SIDES[1:]],
                speedup=round(median(r["gcc"]["total_ns"]/r["two"]["total_ns"]
                                     for r in item["rows"]), 5))


def main():
    cli = ArgumentParser(description=__doc__)
    for field in ("report", "parent", "checker", "grouped"):
        cli.add_argument(field, type=Path)
    cli.add_argument("--seed", required=True)
    cli.add_argument("--jobs", type=int, required=True)
    cli.add_argument("--pairs", type=int, required=True)
    cli.add_argument("--edits", nargs="+", choices=EDITS, required=True)
    a = cli.parse_args()
    data = json.loads(read(a.report)[0])
    validate(data, read(a.parent)[0], a.seed, a.checker, a.grouped, a.edits, a.jobs, a.pairs)
    for item in data["cases"]:
        print(item["name"], stats(item))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("visits report rejected")
