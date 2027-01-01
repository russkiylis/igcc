#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recompute pilot results. Input pairs hold base wall/cpu and candidate wall/cpu in ns."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median

BASE = "dc3dccf4c148a68f3173223567f16105177587c489dcd0ab1c6efa5e393e5639"
TRIAL = "5280de0453c54f8c3ad027258a70803283303e2277b0ecb03b970a68ffbf9d5d"
BOLT_BASE = "ba51f7ef53f53b000ee600dd5c918af211d3cc1e08de255f8e5fe90b2e3ad3e9"
BOLT_TRIAL = "4e2f544a4d892395a01a25769843b86142142fd4230486fbb412bd1613282b89"
EXP2 = "ab9964d15bd4456932677cda84ece4db71acb7e898d151610fdbc2aab0d1413c"
PILOT3 = "5f60f6eaabf1899fbde0c39d7a2d21a497fc0e5c1772598edc4b41b834e761b2"
COMPARISONS = ((0, False), (0, True), (2, True))
CONTROLS = ("matched", "igcc-0.5.0~exp2")
METRICS = ("wall_ns", "cpu_ns")


def require(condition):
    if not condition:
        raise ValueError("unexpected pilot measurements")


def summarize(row, *, pilot3=False):
    require(set(row) == {"opt", "bolt", "control", "images", "pairs"}
            and type(row["opt"]) is int and type(row["bolt"]) is bool
            and (row["opt"], row["bolt"]) in COMPARISONS and row["control"] in CONTROLS)
    base, trial = (BOLT_BASE, BOLT_TRIAL) if row["bolt"] else (BASE, TRIAL)
    if pilot3:
        require(row["bolt"] and row["control"] == CONTROLS[1])
        trial = PILOT3
    if row["control"] == CONTROLS[1]:
        base = EXP2
    require(row["images"] == [base, trial] and type(row["pairs"]) is list and len(row["pairs"]) == 2)
    require(all(type(t) is list and len(t) == 4 and all(type(x) is int and 0 < x < 2**63 for x in t)
                for t in row["pairs"]))
    pairs = row["pairs"]
    speeds = [median(t[k]/t[k+2] for t in pairs) for k in (0, 1)]
    times = [median(t[k] for t in pairs)/1e9 for k in (0, 2)]
    reductions = [100*median(1-t[k+2]/t[k] for t in pairs) for k in (0, 1)]
    return times, speeds, reductions


def compare_private(directory, data, *, pilot3=False):
    """Optional: check locally held records. No private command lines or paths are emitted."""
    names = ("qt", "qt-installed", "qt-bolt", "qt-bolt-installed", "qt-bolt-pair-opt2", "qt-bolt-opt2")
    if pilot3:
        names = ("qt-exp2-0","qt-exp2-2")
    inputs = set()
    for idx, (name, row) in enumerate(zip(names, data, strict=True)):
        report = json.loads((directory/name/"result.json").read_bytes())
        sides = ["base", "leaf"]
        inputs.add(report["inputs"])
        # The first run predates the --installed switch, so also pin the control image.
        require(report["schema"] == 1 and report["variant"] == ("defer" if pilot3 else "foldreuse")
                and report["units"] == 47 and report["jobs"] == 6
                and report["flags"] == ["-std=gnu++20", "-O"+str(row["opt"]), "-g"]
                and report.get("control", "matched" if idx == 0 else "") == row["control"]
                and [report["compilers"][s]["cc1plus"] for s in sides] == row["images"])
        for i, (trial, actual) in enumerate(zip(report["pairs"], row["pairs"], strict=True)):
            require(trial["order"] == sides[::1-2*i]
                    and [trial[s][k] for s in sides for k in METRICS] == actual)
        require(summarize(row,pilot3=pilot3)[1] == [report["median_base_over_leaf"][k] for k in METRICS])
    require(len(inputs) == 1)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--local", type=Path)
    cli.add_argument("--pilot3",type=Path,help="optional pilot3 result directory for a local check")
    args = cli.parse_args()
    data = json.loads(Path(__file__).with_name("qt.json").read_bytes())
    require([(r["opt"], r["bolt"], r["control"]) for r in data] ==
            [(o, b, c) for o, b in COMPARISONS for c in CONTROLS])
    if args.local:
        compare_private(args.local, data)
    for row in data:
        times, speeds, deltas = summarize(row)
        print(row["opt"], "BOLT" if row["bolt"] else "prior", row["control"],
              *(f"{x:.3f} s" for x in times), *(f"{x:.6f}x" for x in speeds),
              *(f"{x:+.2f}%" for x in deltas))

    pilot = json.loads(Path(__file__).with_name("pilot3.json").read_bytes())
    require([r["opt"] for r in pilot] == [0, 2])
    if args.pilot3:
        compare_private(args.pilot3,pilot,pilot3=True)
    for row in pilot:
        times, speeds, deltas = summarize(row,pilot3=True)
        print("pilot3",row["opt"],*(f"{x:.3f} s" for x in times), *(f"{x:+.2f}%" for x in deltas))


if __name__ == "__main__":
    main()
