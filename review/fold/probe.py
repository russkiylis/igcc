#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Account for all cp_fold probes and second writes against an independent run."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path

import stats
from stats import HERE, MODES, load, require, run_pair

SIGNAL = b"igcc-bucket-v1 "
BYPASS = ("component_ref", "expr_stmt", "target_expr", "return_expr")
BUCKETS = (*BYPASS, "decl_constant", "rest")
FIELDS = ("probes", "hits", "different", "defaults", "stores", "changed", "identities", "overwrites")


def validate(code, row):
    require(row.keys() == set(FIELDS) and all(type(n) is int and n >= 0 for n in row.values()),
            "bad counters")
    require(row["hits"] >= row["different"] and row["stores"] >= row["changed"]
            and row["identities"] >= row["overwrites"], "impossible outcomes")
    completed = row["hits"] + row["defaults"] + row["stores"]
    require(completed <= row["probes"], "overlapping outcomes")
    if code in BYPASS:
        require(row["hits"] + row["defaults"] == row["probes"]
                and row["different"] == row["stores"] == 0, "unsafe lookup bypass")
    if code == "decl_constant":
        require(row["probes"] == 0, "unexpected lookup for declaration or constant")


def parse(data):
    records, warnings = {}, []
    expected = [(i, j) for i in range(len(MODES)) for j in range(len(BUCKETS))]
    found = 0
    for line in data.splitlines(keepends=True):
        if not line.startswith(SIGNAL):
            warnings.append(line)
            continue
        fields = line[len(SIGNAL):].split()
        require(found < len(expected) and len(fields) == len(FIELDS) + 2
                and all(v.isdigit() for v in fields), "malformed counters")
        i, j = expected[found]
        require([int(v) for v in fields[:2]] == [i, j], "wrong counter order")
        row = dict(zip(FIELDS, map(int, fields[2:]), strict=True))
        validate(BUCKETS[j], row)
        records.setdefault(MODES[i], {})[BUCKETS[j]] = row
        found += 1
    require(found == len(expected), "missing counters")
    return records, b"".join(warnings)


def compare(rows, previous):
    require(rows.keys() == set(BUCKETS), "wrong code groups")
    counts = Counter()
    for code, row in rows.items():
        validate(code, row)
        counts.update(row)
        if code in BYPASS:
            require(row["defaults"] == previous["unhandled"].get(code, 0), "code frequency")
    for key in ("probes", "hits", "stores", "changed"):
        require(counts[key] == previous[key], "inconsistent " + key)
    require(counts["different"] == previous["replaced_hits"]
            and counts["defaults"] == sum(previous["unhandled"].values())
            and counts["identities"] == counts["changed"], "inconsistent cache activity")


def check_build(control, other, name):
    require(name == "foldprobe", "wrong instrument")
    stats.check_variant(control, other, name)
    original = load(HERE / "fold.json")["fold"]
    require(other["base"] == original["base"] and other["cc1plus"] != original["cc1plus"],
            "instrument provenance")


def verify(data):
    reference = load(HERE / "fold.json")
    stats.verify(reference)
    check_build(data["control"], data["foldprobe"], "foldprobe")
    require(data["archive_sha256"] == reference["archive_sha256"]
            and data["rows"].keys() == reference["rows"].keys(), "changed Qt input")
    totals = {code: Counter() for code in BUCKETS}
    for name, case in data["rows"].items():
        prior = reference["rows"][name]
        require(case["control"] == case["foldprobe"] == prior["control"], "changed object")
        require(case["counters"].keys() == set(MODES), "wrong cache modes")
        for mode, rows in case["counters"].items():
            compare(rows, prior["counters"][mode])
            for code, row in rows.items():
                totals[code].update(row)
    return totals


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("result", type=Path)
    p.add_argument("--run", type=Path)
    p.add_argument("--archive", type=Path)
    args = p.parse_args()
    if args.run:
        require(args.archive, "missing Qt archive")
        run_pair(args, "foldprobe", "IGCC_BUCKET_STATS", check_build, parse)
    for name, counts in verify(load(args.result)).items():
        print(name, dict(counts))
