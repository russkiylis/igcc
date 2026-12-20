#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check repeated optimization nodes in real Qt builds and time independent binaries."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "members"))
from count import quick, require
from observe import load, run_pair

NAMES = "calls hashes fresh defaults current bytes now disagree size".split()
SIGNAL = b"igcc-options-v2 "


def validate(d):
    require(d.keys() == set(NAMES) and all(type(n) is int and n >= 0 for n in d.values()), "fields")
    require(d["disagree"] == 0, "early return would select a different node")
    require(d["hashes"] >= d["calls"] >= d["fresh"] and d["size"] > 0, "counts")
    require(d["bytes"] <= d["defaults"] <= d["calls"] and d["now"] <= d["current"] <= d["calls"],
            "exact representations must also compare equal")


def parse(stderr):
    rows = [line for line in stderr.splitlines(keepends=True) if line.startswith(SIGNAL)]
    require(len(rows) == 1, "missing or repeated option counters")
    row = dict(zip(NAMES, map(int, rows[0][len(SIGNAL):].split()), strict=True))
    validate(row)
    return row, stderr.replace(rows[0], b"")


def build(control, obj, name):
    require(control == load(HERE.parent/"members/result.json")["builds"]["control"], "control")
    require(obj["variant"] == name and name in ("optpeek", "optbytes", "default")
            and obj["cc1plus"] != control["cc1plus"] and obj["patch"] == quick.digest(HERE/(name+".patch")),
            "patch")
    require(obj["jobs"] == control["jobs"] and obj["manifest"] == control["manifest"] and
            all(obj["base"][k] == v for k, v in control["base"].items()), "different input")
    require(obj["base"]["src/gcc/tree.cc"] ==
            "c7e2d091cf2a0f9a002d41311fd01491e41b3b910797cf7d9694b761a4924721", "tree.cc")


def check(data):
    build(data["control"], data["optpeek"], "optpeek")
    expected = {c["id"]: c["object_sha256"] for c in load(quick.LIST)["cases"]}
    require(data["rows"].keys() == expected.keys() and
            data["archive_sha256"] == load(quick.BASE/"quick.json")["archive_sha256"], "inputs")
    total = Counter()
    for key, row in data["rows"].items():
        require(row["control"] == row["optpeek"] == expected[key], "object")
        validate(row["counters"])
        total.update(row["counters"])
    sizes = {r["counters"]["size"] for r in data["rows"].values()}
    require(len(sizes) == 1, "different structures")
    total["size"] = sizes.pop()
    return dict(total)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("result", type=Path)
    p.add_argument("--run", type=Path)
    p.add_argument("--archive", type=Path)
    p.add_argument("--screen", nargs="*", choices=["default", "optbytes"])
    args = p.parse_args()
    if args.run:
        require(args.archive, "Qt input")
        run_pair(args, "optpeek", "IGCC_OPTION_STATS", build, parse)
    data = load(args.result)
    print(check(data))
    if args.screen:
        from check_filter import check_screen
        for name in args.screen:
            obj, series, qt = [load(args.result.parent / (name + "-" + suffix + ".json"))
                               for suffix in ("build", "syntax", "screen")]
            build(data["control"], obj, name)
            same = load(HERE.parent/"fold/data/again-syntax.json")
            score, real = check_screen(data["control"], data["optpeek"], name, obj, series, same, qt)
            print(name, score["metrics"], real["median_seconds"], real["speedup"])
