#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate local evidence and print aggregates without paths or compiler IDs."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import re

from scale import CASES, source
from compare import DIAGNOSTICS, QT


def require(condition, message):
    if not condition:
        raise ValueError(message)


def hashed(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def outputs(record, good=True):
    require(hashed(record["input"]), "input digest")
    code, diag, asm, deps = record["products"]
    require(type(code) is int and code == int(not good) and hashed(diag), "status or diagnostics")
    require(all(hashed(v) or (not good and v is None) for v in (asm, deps)), "compiler output digest")


def summarize(rows, trial):
    result = {}
    for i, name in enumerate(("wall", "cpu")):
        ratios = [r[trial][i] / r["base"][i] for r in rows]
        result[name] = dict(median_ratio=median(ratios), wins=sum(x < 1 for x in ratios), pairs=len(rows))
    return result


def verify(synthetic, qt, rounds):
    require(type(rounds) is int and rounds in range(2, 65, 2), "invalid pair count")
    images = synthetic["images"]
    require(set(images) == {"base", "leaf"} and all(map(hashed, images.values()))
            and images["base"] != images["leaf"], "compiler images")
    require(qt["images"] == {"base": images["base"], "stack": images["leaf"]}, "Qt compiler mismatch")
    require(set(qt["diagnostics"]) == set(DIAGNOSTICS), "diagnostic cases")
    for name, (good, text) in DIAGNOSTICS.items():
        record = qt["diagnostics"][name]
        outputs(record, good)
        require(record["input"] == sha256((text + "\n").encode()).hexdigest(), "diagnostic input")
    result, qt_rows = {}, []
    for data, trial, expected in ((synthetic, "leaf", CASES), (qt, "stack", QT)):
        require(set(data["cases"]) == set(expected), "unexpected or missing inputs")
        for name, record in data["cases"].items():
            outputs(record)
            rows = record["rows"]
            require(len(rows) == rounds, "pair count")
            for i, row in enumerate(rows):
                order = [trial, "base"] if i % 2 else ["base", trial]
                require(list(row) == order, "pair order")
                for times in row.values():
                    require(isinstance(times, list) and len(times) == 2
                            and all(type(v) is int and v > 0 for v in times), "invalid timing")
            if trial == "leaf":
                require(record["input"] == sha256(source(name).encode()).hexdigest(), "synthetic input")
            else:
                qt_rows.extend(rows)
            result[name] = summarize(rows, trial)
    result["qt"] = summarize(qt_rows, "stack")
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("synthetic", type=Path)
    parser.add_argument("qt", type=Path)
    parser.add_argument("--rounds", type=int, default=8)
    args = parser.parse_args()
    report = verify(json.loads(args.synthetic.read_bytes()), json.loads(args.qt.read_bytes()), args.rounds)
    print(json.dumps(report, indent=2))
