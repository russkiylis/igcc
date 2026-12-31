#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check input identity, diagnostics, pair order and times in a cursor experiment."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re

from compare import NAMES, cc, declarations, summary
from diagnostics import probes


def require(condition, problem):
    if not condition:
        raise ValueError(problem)


def digest(text):
    return sha256(text.encode()).hexdigest()


def valid_hash(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def products(case, name, good):
    status, stderr, asm, dep = case["products"]
    require(type(status) is int and status == int(not good), name + " status")
    require(valid_hash(stderr) and (good or stderr != digest("")), name + " diagnostics")
    for item in (asm, dep):
        require((not good and item is None) or (valid_hash(item) and (not good or item != digest(""))),
                name + " products")


def verify(data, reference=None):
    count = data["rounds"]
    require(type(count) is int and count in range(2,65,2), "round count")
    images = data["images"]
    require(set(images) == {"base", "tail"} and all(map(valid_hash, images.values()))
            and images["base"] != images["tail"], "compiler images")
    require(set(data["diagnostics"]) == {probe[0] for probe in probes()}, "diagnostic coverage")
    for name, std, text, good in probes():
        case = data["diagnostics"][name]
        require(case["input"] == digest(text) and case["std"] == std, name + " input")
        products(case, name, good)
    require(data["cases"] and set(data["cases"]) <= set(NAMES) | set(cc.QT), "cases")
    stats = {}
    for name, case in data["cases"].items():
        products(case, name, True)
        require(valid_hash(case["input"]), name + " digest")
        if name in NAMES:
            require(case["input"] == digest(declarations(NAMES[name])), name + " input")
        if reference is not None:
            require(reference["cases"][name]["input"] == case["input"], name + " reference")
        rows = case["rows"]
        require(len(rows) == count, name + " rounds")
        for i, row in enumerate(rows):
            require(list(row) == ["base", "tail"][::1 if i%2 == 0 else -1], name + " order")
            for times in row.values():
                require(isinstance(times, list) and len(times) == 2
                        and all(type(t) is int and t > 0 for t in times), name + " times")
        stats[name] = summary(rows)
    return stats


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path)
    cli.add_argument("--reference", type=Path)
    args = cli.parse_args()
    record = json.loads(args.report.read_bytes())
    reference = json.loads(args.reference.read_bytes()) if args.reference else None
    for name, stats in verify(record, reference).items():
        print(name, stats)
