#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify boundary input hashes, complete pairing and signed memory deltas."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

from edges import CASES, source
from verify import hashed, require, summarize


def verify(data, rounds):
    require(type(rounds) is int and rounds in range(2, 33, 2), "rounds")
    images = data["images"]
    require(set(images) == {"base", "step"} and images["base"] != images["step"]
            and all(map(hashed, images.values())), "images")
    reverse = data["reverse"]
    require(type(reverse) is bool and type(data["checking"]) is bool, "flags")
    require(list(data["cases"]) == list(CASES)[::-1 if reverse else 1], "input order")
    result = {}
    for name, case in data["cases"].items():
        require(case["input"] == sha256(source(name).encode()).hexdigest(), "input hash")
        require(isinstance(case["products"], list) and len(case["products"]) == 3
                and all(map(hashed, case["products"])), "product digests")
        rows = case["rows"]
        require(len(rows) == rounds, "pair count")
        for i, row in enumerate(rows):
            order = ["step", "base"] if (i + int(reverse)) % 2 else ["base", "step"]
            require(list(row) == order, "pair order")
            for values in row.values():
                require(isinstance(values, list) and len(values) == 4 and
                        all(type(x) is int and x > 0 for x in values), "timing or memory")
        stats = summarize(rows)
        result[name] = dict(saved_mib=stats["saved_mib"], rss_wins=stats["rss_wins"],
                            wall_ratio=stats["wall_ratio"], wall_wins=stats["wall_wins"])
    aliases = [v["saved_mib"] for k, v in result.items() if k.startswith("aliases-")]
    return dict(runtime_checking=data["checking"], pairs_per_case=rounds,
                median_alias_saved_mib=median(aliases), cases=result)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--rounds", type=int, default=4)
    args = parser.parse_args()
    print(json.dumps(verify(json.loads(args.report.read_bytes()), args.rounds), indent=2))
