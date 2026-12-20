#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure GCC's ad-hoc location table without timing the instrumented binary."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "members"))
from count import quick, require
from observe import load, run_pair

SOURCE = "398e05818ceda337d48716efb2792e1ef079407c4e2e4a935f94cb167510ae8e"
SIGNAL = b"igcc-loc-v1 "
FIELDS = "probes inserted hashes comparisons grown scanned blocks visited rebuilds".split()


def validate(row):
    require(row.keys() == set(FIELDS) and all(type(n) is int and n >= 0 for n in row.values()),
            "bad counters")
    require(row["rebuilds"] == 0, "unexpected PCH")
    require(row["probes"] >= row["inserted"] and
            row["comparisons"] >= row["probes"] - row["inserted"], "lookup accounting")
    extra = row["hashes"] - row["probes"]
    require(row["grown"] <= extra <= row["scanned"] and bool(extra) == bool(row["grown"]),
            "table growth")
    require(row["visited"] % 128 == 0 and row["blocks"] <= row["inserted"]
            and row["visited"] <= 2 * row["inserted"], "array reallocation")


def check_growth(row):
    # One active map per file here. GCC 14 libiberty/hashtab.c prime_tab,
    # starting with higher_prime_index(100). No deletion on this path.
    sizes = (127, 251, 509, 1021, 2039, 4093, 8191, 16381, 32749, 65521,
             131071, 262139, 524287, 1048573, 2097143)
    n, grows = row["inserted"], row["grown"]
    require(0 < n and grows < len(sizes), "outside measured sizes")
    thresholds = [(size * 3 + 3) // 4 for size in sizes]
    # An insertion probe at exactly 75% occupancy can be a duplicate.
    require((grows == 0 or thresholds[grows-1] <= n) and n <= thresholds[grows],
            "inconsistent expansion count")
    require(row["scanned"] == sum(sizes[:grows]) and
            row["hashes"] - row["probes"] == sum(thresholds[:grows]), "rehash work")
    capacity = max(128, 1 << (n - 1).bit_length())
    require(row["blocks"] == capacity.bit_length() - 7 and row["visited"] == capacity - 128,
            "wrong number of pointer updates")


def parse(data):
    warnings = []
    counters = None
    for line in data.splitlines(keepends=True):
        if line.startswith(SIGNAL):
            fields = line[len(SIGNAL):].split()
            require(counters is None and len(fields) == len(FIELDS)
                    and all(s.isdigit() for s in fields), "bad counters")
            counters = dict(zip(FIELDS, map(int, fields), strict=True))
            validate(counters)
        else:
            warnings.append(line)
    require(counters is not None, "missing counters")
    return counters, b"".join(warnings)


def check_build(control, other, name):
    require(control == load(HERE.parent / "members/result.json")["builds"]["control"], "control")
    require(other["variant"] == name and name in ("locprobe", "locindex", "locorder")
            and other["cc1plus"] != control["cc1plus"]
            and other["patch"] == quick.digest(HERE / (name + ".patch")), "wrong compiler")
    require(other["jobs"] == control["jobs"] and other["manifest"] == control["manifest"]
            and all(other["base"][k] == v for k, v in control["base"].items()), "different base")
    require(other["base"]["src/libcpp/line-map.cc"] == SOURCE, "line map source")
    if name == "locorder":
        require(other["layers"] == {v: quick.digest(HERE / (v + ".patch"))
                                    for v in ("locindex", name)}, "wrong patch order or inputs")


def verify(data):
    check_build(data["control"], data["locprobe"], "locprobe")
    require(data["archive_sha256"] == load(quick.BASE / "quick.json")["archive_sha256"], "Qt archive")
    expected = {c["id"]: c["object_sha256"] for c in load(quick.LIST)["cases"]}
    require(data["rows"].keys() == expected.keys(), "wrong inputs")
    totals = Counter()
    for name, row in data["rows"].items():
        require(row["control"] == row["locprobe"] == expected[name], "object mismatch")
        validate(row["counters"])
        check_growth(row["counters"])
        totals.update(row["counters"])
    return totals


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("result", type=Path)
    p.add_argument("--run", type=Path)
    p.add_argument("--archive", type=Path)
    args = p.parse_args()
    if args.run:
        require(args.archive, "missing Qt archive")
        run_pair(args, "locprobe", "IGCC_LOC_STATS", check_build, parse)
    totals = verify(load(args.result))
    print(dict(totals), "hashes during growth", totals["hashes"] - totals["probes"])
