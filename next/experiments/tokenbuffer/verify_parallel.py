#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check whole-batch pairing and summarize elapsed time and sampled anonymous RSS."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median, stdev

from verify import QT, hashed, require


def summarize(rows):
    def column(side, index, divisor=1):
        return [r[side][index] / divisor for r in rows]
    ratios = [r["step"][0] / r["base"][0] for r in rows]
    saved = [(r["base"][2] - r["step"][2]) / 1024 for r in rows]
    result = {}
    for side in ("base", "step"):
        wall = column(side, 0, 1e9)
        result[side] = dict(wall_median_s=median(wall), wall_sample_sd_s=stdev(wall),
                            cpu_median_s=median(column(side, 1, 1e9)),
                            anon_peak_median_mib=median(column(side, 2, 1024)))
    result["paired"] = dict(pairs=len(rows), wall_ratio=median(ratios),
                            wall_ratio_sample_sd=stdev(ratios), wall_wins=sum(v < 1 for v in ratios),
                            cpu_ratio=median(r["step"][1] / r["base"][1] for r in rows),
                            anon_peak_saved_mib=median(saved), anon_wins=sum(v > 0 for v in saved),
                            min_samples=min(v[3] for row in rows for v in row.values()))
    return result


def verify(data, jobs, rounds, reference=None):
    require(type(jobs) is int and jobs in (3, 6, 12, 24) and data["jobs"] == jobs, "jobs")
    require(type(rounds) is int and rounds in range(2, 33, 2) and len(data["rows"]) == rounds, "rounds")
    require(data["interval_ns"] == 10_000_000 and type(data["reverse"]) is bool, "sampling interval")
    images = data["images"]
    require(set(images) == {"base", "step"} and images["base"] != images["step"]
            and all(map(hashed, images.values())), "images")
    files = {Path(path).name for path in QT.values()}
    require(set(data["inputs"]) == set(data["products"]) == files, "Qt file set")
    for name in files:
        products = data["products"][name]
        require(hashed(data["inputs"][name]) and isinstance(products, list) and len(products) == 3
                and all(map(hashed, products)), "digests")
    if reference is not None:
        require(reference["reverse"] != data["reverse"]
                and all(reference[k] == data[k] for k in ("jobs", "images", "inputs", "products")),
                "different images, inputs or outputs on repeat")
    for i, row in enumerate(data["rows"]):
        order = ["step", "base"] if (i + int(data["reverse"])) % 2 else ["base", "step"]
        require(list(row) == order, "pair order")
        for values in row.values():
            require(isinstance(values, list) and len(values) == 4 and all(type(v) is int and v > 0 for v in values)
                    and values[3] >= 2, "invalid wall, CPU, RSS or sample count")
    return summarize(data["rows"])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("repeat", nargs="?", type=Path)
    parser.add_argument("--jobs", type=int, default=12)
    parser.add_argument("--rounds", type=int, default=6)
    args = parser.parse_args()
    data = json.loads(args.report.read_bytes())
    result = {"run": verify(data, args.jobs, args.rounds)}
    if args.repeat:
        other = json.loads(args.repeat.read_bytes())
        result["repeat"] = verify(other, args.jobs, args.rounds, data)
        result["combined"] = summarize(data["rows"] + other["rows"])
    print(json.dumps(result, indent=2))
