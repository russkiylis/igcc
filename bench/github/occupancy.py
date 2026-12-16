#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Partition elapsed build time by concurrent CMake object jobs in a verified Ninja log."""
import argparse
from collections import Counter
import json

import check
from other_hosts import ROOT, STANDS, selected
from igcc_bars import chart


def measure(intervals, jobs, wall_ms):
    """Sweep half-open intervals. Equal boundary times are processed as one event."""
    check.require(jobs > 0 and intervals and wall_ms > 0, "empty measurement")
    # In this run GNU time prints h:mm:ss after one hour and m:ss.cc otherwise.
    tolerance = 1000 if wall_ms >= 3_600_000 else 10
    events = Counter()
    for start, end in intervals.values():
        check.require(0 <= start <= end < wall_ms + tolerance, "bad interval")
        events[start] += 1
        events[end] -= 1
    prev = active = 0
    counts = [0] * (jobs + 1)
    for t in sorted(events):
        counts[active] += t - prev
        active += events[t]
        check.require(0 <= active <= jobs, "more concurrent object jobs than Ninja slots")
        prev = t
    # GNU time has a coarser resolution than Ninja. Include startup and shutdown in the residual.
    counts[0] += wall_ms - prev
    check.require(active == 0 and counts[0] >= 0 and sum(counts) == wall_ms, "invalid elapsed time")
    total = sum(end - start for start, end in intervals.values())
    check.require(sum(i * ms for i, ms in enumerate(counts)) == total, "lost object time")
    return dict(concurrent_ms=counts, wall_ms=wall_ms, total_object_ms=total)


def analyze(machine):
    root = ROOT if machine == "pc" else ROOT / machine
    target, count, jobs = ("all", 8691, 10) if machine == "pc" else STANDS[machine]
    drivers = ["gcc", "igcc"]
    if (root / "runs/real-clang-build.time").exists():
        drivers.append("clang")
    result = dict(objects=count, jobs=jobs, target=target, compilers={})
    plan, _ = check.pair(root / "plans", "real")
    for driver in drivers:
        label = "real-" + driver
        source = check.plan(root / "plans", "real", driver)[0] if driver == "clang" else plan
        actual = selected(root / "runs", label, source, target, count)
        identity = {k: v[:2] for k, v in actual.items()}
        if driver == "gcc":
            expected = identity
        check.require(identity == expected, "changed outputs or sources")
        timing = check.timing(root / "runs", label, actual, jobs, target)
        rows = check.read(root / "runs" / (label + ".ninja_log")).decode().splitlines()
        intervals = {}
        for row in rows[1:]:
            start, end, _, name, _ = row.split("\t")
            if name in actual:
                intervals[name] = (int(start), int(end))
        costs = {key: end - start for key, (start, end) in intervals.items()}
        if driver == "gcc":
            top = sorted(costs, key=lambda k: (-costs[k], k))[:100]
        data = measure(intervals, jobs, round(timing["seconds"] * 1000))
        data["by_input_ms"] = timing["sum_object_ms"]
        data["gcc_top_100_ms"] = sum(costs[name] for name in top)
        check.require(data["total_object_ms"] == sum(data["by_input_ms"].values()), "wrong sum")
        result["compilers"][driver] = data
    return result


def figure(machine, data):
    jobs = data["jobs"]
    groups = []
    for title, key in ((f"All {jobs} jobs compiling", slice(-1, None)),
                       (f"1 to {jobs-1} jobs compiling", slice(1, -1)),
                       ("No object jobs running", slice(0, 1))):
        times = [sum(data["compilers"][d]["concurrent_ms"][key]) / 1000
                 for d in ("gcc", "igcc", "clang") if d in data["compilers"]]
        groups.append((title, "", times))
    target = {"all": "Qt 6.8.2", "Core": "Qt Core only"}[data["target"]]
    name = {"pc": "Ryzen 5 3600", "arm": "ARM64 VM", "x86": "Core i3 M 380"}[machine]
    return chart(target + "   /   " + name,
                 f"Clean build   ·   Ninja -j{jobs}   ·   Time with C/C++ jobs running   ·   One scale across groups",
                 groups, "The three intervals add up to build time. Other tasks may run in parallel. Qt flags vary for Clang."
                 if "clang" in data["compilers"] else
                 "The three intervals add up to build time. Linking and other tasks may run in parallel.",
                 common_scale=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("machine", choices=["pc", *STANDS])
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    record = analyze(args.machine)
    out = ROOT if args.machine == "pc" else ROOT / args.machine
    for name, content in (("occupancy.json", json.dumps(record, sort_keys=True, indent=2) + "\n"),
                          ("occupancy.svg", figure(args.machine, record))):
        dest = out / name
        if args.write:
            dest.write_text(content)
        check.require(dest.read_text() == content, "stale evidence " + str(dest))
    print(args.machine, "elapsed ms by concurrent object job count",
          {k: v["concurrent_ms"] for k, v in record["compilers"].items()})
