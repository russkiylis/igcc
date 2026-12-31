#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recheck a local group.json. Emit arithmetic and coverage only."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median

import precompute as fast
from precompute import canonical, digest, h, need, read
import verify_holdout as old

SIDES = ("gcc", "batch", "index")
FIELDS = {"format", "reference", "identity", "generation", "anchor", "paths", "jobs",
          "seed", "control", "seal_ns", "index_ns", "edits"}


def receipt(choices):
    return digest(canonical(sorted((str(src), product, digest(dep))
                                   for src, (product, dep) in choices.items())))


def source(checker):
    files = ("inputs.cc", "precompute.py", "study.py", "verify_index.py")
    pins = {name: digest(read(fast.HERE/name)[0]) for name in files}
    pins["binary"] = digest(read(checker)[0])
    return digest(canonical(pins))


def order(i):
    return list(SIDES if i % 2 == 0 else reversed(SIDES))


def count(n, bound=2**63-1):
    return type(n) is int and 0 <= n <= bound


def check_index(row, edges):
    need(set(row) == old.FIELDS-{"rules"} | {"memory_bytes", "attempted"}
         and type(row["attempted"]) is bool and count(row["memory_bytes"], fast.MAX_LIVE)
         and (row["hits"] == 0) == (row["memory_bytes"] == 0)
         and (row["attempted"] or not row["hits"]), "invalid index state")
    # Reuse the original time and edge accounting without guessing any hit reason.
    timing = {k: v for k, v in row.items() if k in old.FIELDS}
    need(count(row["lookup_ns"]) and 0 < row["lookup_ns"] <= row["setup_ns"]
         and count(row["hits"]) and count(row["compiled"])
         and row["compiled"]+row["hits"] == edges, "invalid index counters")
    timing.update(lookup_ns=0, hits=0, compiled=edges, rules={})
    old.step(timing, edges)


def check(data, edits, pairs, jobs, checker=None):
    need(type(data) is dict and type(data["format"]) is int and data["format"] in (2,3),
         "invalid report format")
    current = data["format"] == 3
    if current:
        need(checker is not None and data["source"] == source(checker), "different checker or code")
    else:
        need(checker is None, "legacy report lacks a checker fingerprint")
    need(set(data) == (FIELDS | {"source"} if current else FIELDS)
         and data["reference"] == old.measurement()
         and all(old.fingerprint(data[k]) for k in ("identity", "generation", "anchor"))
         and count(data["jobs"], 12) and data["jobs"] == jobs > 0
         and all(count(data[k]) and data[k] for k in ("paths", "seal_ns", "index_ns")),
         "unexpected experiment")
    edges = data["control"]["edges"]
    def result(row):
        return row["outputs"], row["link_deps"]
    for k in ("seed", "control"):
        need(data[k]["stage"] == k, "missing control")
        old.step(data[k], edges)
    original = result(data["control"])
    need(result(data["seed"]) == original, "seed mismatch")
    need(type(data["edits"]) is list and edits and len(set(edits)) == len(edits)
         and [c["edit"] for c in data["edits"]] == list(edits) and pairs in (1, 2, 4),
         "unexpected sample")
    output = []
    total = [0, 0, 0]
    for case in data["edits"]:
        name = case["edit"]
        rows = case["pairs"]
        fields = {"edit", "changed", "pairs", "checked"}
        if current:
            fields.update(("orders", "restored", "expected"))
            need(case["orders"] == [order(i) for i in range(pairs)]
                 and old.fingerprint(case["expected"])
                 and case["restored"] == [case["expected"]] * pairs
                 and (case["checked"] == 0) == (case["expected"] == digest(canonical([]))),
                 "changed order or restored payload")
        need(set(case) == fields and
             (name == "touch" or h.NAME.fullmatch(name.encode("ascii"))) and
             count(case["checked"], edges) and type(rows) is list and len(rows) == pairs,
             "incomplete case")
        products = set()
        for group in rows:
            need(type(group) is dict and set(group) == set(SIDES), "partial group")
            for i, side in enumerate(SIDES):
                row = group[side]
                need(row["stage"] == side, "incorrect side")
                if side == "index":
                    check_index(row, edges)
                else:
                    old.step(row, edges)
                if side != "gcc":
                    need(row["hits"] == case["checked"], "different coverage")
                total[i] += row["total_ns"]
                products.add(result(row))
            reason = "feature" if name == "touch" else "unchanged"
            need(reason not in group["batch"]["rules"], "wrong edit reason")
        need(len(products) == 1 and case["changed"] is (original not in products)
             and (name != "touch" or not case["changed"]), "edited products disagree")
        def med(side, field):
            return median(g[side][field] for g in rows)
        output.append([case["checked"], int(case["changed"]),
                       *[med(s, "total_ns") for s in SIDES],
                       *[med(s, "lookup_ns") for s in SIDES[1:]],
                       max(g["index"]["memory_bytes"] for g in rows),
                       sum(g["index"]["attempted"] for g in rows),
                       sum(g["index"]["total_ns"] < g["gcc"]["total_ns"] for g in rows)])
    return dict(edges=edges, paths=data["paths"], jobs=jobs, pairs=pairs,
                initial=[data["control"]["total_ns"], data["seed"]["total_ns"],
                         data["seal_ns"], data["index_ns"]], cases=output, total=total)


def load(path):
    raw = read(path, 2<<20)[0]
    doc = json.loads(raw)
    need(raw == canonical(doc)+b"\n", "noncanonical report")
    return doc


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path)
    cli.add_argument("--checker", type=Path, help="required for format 3, omit for legacy format 2")
    cli.add_argument("--jobs", type=int, required=True)
    cli.add_argument("--pairs", type=int, required=True)
    cli.add_argument("--edits", nargs="+", required=True)
    args = cli.parse_args()
    try:
        print(json.dumps(check(load(args.report), args.edits, args.pairs, args.jobs, args.checker)))
    except h.INVALID:
        cli.exit(1, "invalid index study\n")
