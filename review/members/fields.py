#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Distribution of visited fields per lookup. Reconcile with an independent counter."""
import argparse
import json
from pathlib import Path
import count
from count import require, quick


COLUMNS = ("calls steps found hit_steps complete complete_steps want_type anonymous "
           "repeated repeated_steps changed").split()
MINIMUM = (0, 1, 4, 8, 16, 64, 256, 1024)
SIGNAL = b"igcc-fields-v1 "


def parse(data):
    lines = data.splitlines(keepends=True)
    rows = []
    for line in lines:
        if line.startswith(SIGNAL):
            group, *values = map(int, line[len(SIGNAL):].split())
            require(group == len(rows) and len(values) == len(COLUMNS), "invalid bucket")
            rows.append(dict(zip(COLUMNS, values)))
    return rows, b"".join(s for s in lines if not s.startswith(SIGNAL))


def check(rows):
    require(len(rows) == len(MINIMUM), "wrong bucket count")
    for i, row in enumerate(rows):
        require(row.keys() == set(COLUMNS) and all(type(v) is int and v >= 0 for v in row.values()),
                "invalid column")
        low = MINIMUM[i]
        high = MINIMUM[i + 1] - 1 if i + 1 < len(MINIMUM) else 2**32-1
        for label, work in (("calls", "steps"), ("found", "hit_steps"), ("complete", "complete_steps"),
                            ("repeated", "repeated_steps")):
            n, steps = row[label], row[work]
            require(n <= row["calls"] and steps <= row["steps"] and low*n <= steps <= high*n, "range")
            left = row["calls"] - n
            require(low*left <= row["steps"] - steps <= high*left, "complement")
        require(row["want_type"] <= row["calls"] and row["anonymous"] <= row["calls"]
                and row["changed"] + row["repeated"] <= row["calls"], "call count")
        if not i:
            require(row["anonymous"] == row["found"] == 0, "empty lookup")


def verify(data, reference):
    count.verify(reference)
    require(data["plan"] == reference["plan"] and data["rows"].keys() == reference["rows"].keys(),
            "wrong inputs")
    control = reference["builds"]["control"]
    metered = data["builds"]["fields"]
    require(data["builds"]["control"] == control and metered["base"] == control["base"]
            and metered["variant"] == "fields" and metered["cc1plus"] != control["cc1plus"]
            and metered["patch"] == quick.digest(count.HERE / "fields.patch"), "compiler identity")
    for name, row in data["rows"].items():
        original = reference["rows"][name]
        require(row["control"] == row["fields"] == original["control"], "changed object")
        check(row["counters"])
        for new, old in (("calls", "fields"), ("steps", "field_steps")):
            require(sum(b[new] for b in row["counters"]) == original["counters"][old],
                    "disagreement with independent counters")
    total = [{k: sum(r["counters"][i][k] for r in data["rows"].values()) for k in COLUMNS}
             for i in range(len(MINIMUM))]
    check(total)
    return total


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file", type=Path)
    ap.add_argument("--run", type=Path)
    args = ap.parse_args()
    if args.run:
        count.run(args.run.resolve(), args.file, "fields", parse, check)
    result = verify(json.loads(args.file.read_text()), json.loads((count.HERE / "result.json").read_text()))
    print("min", *COLUMNS)
    for label, row in zip(MINIMUM, result):
        print(label, *row.values())
