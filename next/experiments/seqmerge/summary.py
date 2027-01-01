#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Summarize the two microbenchmarks beside their unchanged control."""
from argparse import ArgumentParser
from math import isfinite
from pathlib import Path
from statistics import median

SIZES = (0,1,2,8,16)
MODES = ("fused", "empty", "control")


def rows(data):
    records = {}
    schedule = [(n, i) for n in SIZES for i in range(6)]
    for line, (n, i) in zip(data.splitlines(), schedule, strict=True):
        size, step, a, b = line.split()
        x, y = float(a), float(b)
        if (int(size), int(step)) != (n, i) or not 0 < x or not 0 < y or not isfinite(x+y):
            raise ValueError("bad measurement")
        records.setdefault(n, []).append([x,y])
    return records


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("prefix")
    a = cli.parse_args()
    for mode in MODES:
        values = rows((a.folder/f"{a.prefix}-{mode}.txt").read_text())
        print(mode, "ns per call and paired time ratio")
        for size, pairs in values.items():
            x,y = zip(*pairs, strict=True)
            print(size, f"{median(x):.2f} {median(y):.2f} {median(b/a for a,b in pairs):.4f}")


if __name__ == "__main__":
    main()
