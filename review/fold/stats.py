#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Profile GCC's two cp_fold maps without using the instrumented binary for timings."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "members"))
from count import quick, require
from observe import load, run_pair

SIGNAL = b"igcc-fold-v1 "
COLUMNS = ("calls probes hits replaced_hits save_copies stores changed restricted "
           "visits repeats clears active cleared").split()
MODES = ("other", "mce_false")


def validate(row):
    counts = row["unhandled"]
    require(set(row) == set(COLUMNS) | {"unhandled"} and isinstance(counts, dict), "column names")
    require(all(type(row[k]) is int and row[k] >= 0 for k in COLUMNS), "bad counter")
    require(all(re.fullmatch("[a-zA-Z_][a-zA-Z_0-9]*", key) and type(n) is int and n > 0
                for key, n in counts.items()), "unexpected tree codes")
    require(row["calls"] >= row["probes"] >= row["hits"] >= row["replaced_hits"] >= row["save_copies"],
            "cache hits")
    require(row["hits"] + row["restricted"] + row["stores"] + sum(counts.values()) <= row["probes"],
            "overlapping outcomes")
    require(row["changed"] <= row["stores"] and row["repeats"] <= row["visits"], "outcome")
    require(row["active"] <= min(row["clears"], row["cleared"]), "clear count")


def parse(data):
    records, warnings = {}, []
    for line in data.splitlines(keepends=True):
        if not line.startswith(SIGNAL):
            warnings.append(line)
            continue
        raw = line[len(SIGNAL):].decode("ascii").split()
        require(len(records) < 2 and raw and raw[0] == str(len(records)), "counter order")
        row = dict(zip(COLUMNS, map(int, raw[1:len(COLUMNS)+1]), strict=True))
        codes = row["unhandled"] = {}
        for pair in raw[len(COLUMNS)+1:]:
            key, value = pair.split("=")
            require(key not in codes, "duplicate code")
            codes[key] = int(value)
        validate(row)
        records[MODES[len(records)]] = row
    require(len(records) == 2, "missing counters")
    return records, b"".join(warnings)


def check_variant(control, other, name):
    require(control == load(HERE.parent / "members/result.json")["builds"]["control"], "wrong control")
    require(other["variant"] == name and other["cc1plus"] != control["cc1plus"]
            and other["patch"] == quick.digest(HERE / (name + ".patch")), "wrong patch")
    require(other["jobs"] == control["jobs"] and other["manifest"] == control["manifest"]
            and all(other["base"][k] == v for k, v in control["base"].items()), "different base")
    require(other["base"]["src/gcc/cp/cp-gimplify.cc"] ==
            "5a7da934f8d31e41adcf40017012d502c1701ed459d3e0a7acee8d98b2cb5cc3", "GCC source")


def check_build(control, other, name):
    require(name == "fold", "wrong instrument")
    check_variant(control, other, name)


def verify(data):
    check_build(data["control"], data["fold"], "fold")
    require(data["archive_sha256"] == load(quick.BASE / "quick.json")["archive_sha256"], "archive")
    expected = {c["id"]: c["object_sha256"] for c in load(quick.LIST)["cases"]}
    require(data["rows"].keys() == expected.keys(), "cases")
    totals = {k: Counter() for k in MODES}
    codes = {k: Counter() for k in MODES}
    for name, case in data["rows"].items():
        require(case["control"] == case["fold"] == expected[name], "object mismatch")
        rows = case["counters"]
        require(set(rows) == set(MODES) and rows["mce_false"]["clears"] == rows["other"]["clears"],
                "maps or resets")
        for k in MODES:
            validate(rows[k])
            totals[k].update({f: rows[k][f] for f in COLUMNS})
            codes[k].update(rows[k]["unhandled"])
    return totals, codes


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("result", type=Path)
    p.add_argument("--run", type=Path)
    p.add_argument("--archive", type=Path)
    args = p.parse_args()
    if args.run:
        require(args.archive, "missing Qt archive")
        run_pair(args, "fold", "IGCC_FOLD_STATS", check_build, parse)
    totals, codes = verify(load(args.result))
    for mode in MODES:
        print(mode, dict(totals[mode]))
        print("default", sum(codes[mode].values()), codes[mode].most_common(6))
