#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate paired records and recompute time and per-process peak memory."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median
import re

from measure import QT


def require(ok, label):
    if not ok:
        raise ValueError(label)


def hashed(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def summarize(rows):
    def change(column, divisor=1):
        return median((r["base"][column] - r["step"][column]) / divisor for r in rows)
    def ratio(column):
        return median(r["step"][column] / r["base"][column] for r in rows)
    def wins(column):
        return sum(r["step"][column] < r["base"][column] for r in rows)
    return dict(pairs=len(rows), wall_ratio=ratio(0), wall_wins=wins(0),
                cpu_ratio=ratio(1), cpu_wins=wins(1),
                base_mib=median(r["base"][2] for r in rows) / 1024,
                step_mib=median(r["step"][2] for r in rows) / 1024,
                saved_mib=change(2, 1024), rss_wins=wins(2), fewer_minor_faults=change(3))


def verify(data, rounds, reference=None):
    require(type(rounds) is int and rounds in range(2, 65, 2), "rounds")
    images = data["images"]
    require(data["platform"] in ("linux", "darwin"), "unknown RSS units")
    require(set(images) == {"base", "step"} and all(map(hashed, images.values()))
            and images["base"] != images["step"], "images")
    reverse = data["reverse"]
    require(type(reverse) is bool and list(data["cases"]) == list(QT)[::-1 if reverse else 1],
            "case order")
    if reference is not None:
        require(reference["platform"] == data["platform"] and reference["images"] == images
                and reference["reverse"] != reverse, "expected reversed run on same images")
    result, merged, first = {}, [], []
    for name, case in data["cases"].items():
        require(hashed(case["input"]) and len(case["products"]) == 3 and
                all(map(hashed, case["products"])), "digests")
        if reference is not None:
            prior = reference["cases"][name]
            require(all(prior[key] == case[key] for key in ("input", "products")), "repeated products")
        rows = case["rows"]
        require(len(rows) == rounds, "pair count")
        for i, row in enumerate(rows):
            order = ["step", "base"] if (i + int(reverse)) % 2 else ["base", "step"]
            require(list(row) == order, "pair order")
            for sample in row.values():
                require(isinstance(sample, list) and len(sample) == 4
                        and all(type(x) is int and x > 0 for x in sample), "invalid measurement")
        result[name] = summarize(rows)
        merged.extend(rows)
        first.append(rows[0])
    result["first_pairs"] = summarize(first)
    result["all"] = summarize(merged)
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("repeat", nargs="?", type=Path)
    parser.add_argument("--rounds", type=int, default=8)
    args = parser.parse_args()
    data = json.loads(args.report.read_bytes())
    result = {"run": verify(data, args.rounds)}
    if args.repeat:
        other = json.loads(args.repeat.read_bytes())
        result["repeat"] = verify(other, args.rounds, data)
    print(json.dumps(result, indent=2))
