#!/usr/bin/env python3
"""Recalculate the local historical comparison or verify and summarize a new JSON file."""
from argparse import ArgumentParser
import json
import math
from pathlib import Path
from statistics import median

import experiment as e


def history():
    for config in ("Debug", "RelWithDebInfo", "Release"):
        path = e.REPO/f"releases/0.3.0/measurements/installed-{config}.json"
        print(config, "| core, empty, warm (ms) | empty/core - 1 | paired | slower")
        for trial in json.loads(path.read_text())["trials"]:
            core, empty, warm = (trial["ms"]["igcc-"+key] for key in ("core", "empty", "warm"))
            e.require(len(core) == len(empty) == len(warm) == trial["rounds"], "missing samples")
            pairs = [(cold/base)-1 for cold, base in zip(empty, core)]
            print(f'{trial["name"]} | {median(core):.2f} {median(empty):.2f} {median(warm):.2f}'
                  f' | {median(empty)/median(core)-1:+.2%} | {median(pairs):+.2%}'
                  f' | {sum(p > 0 for p in pairs)}/{len(pairs)}')
    for name in ("qt-017", "qt-first", "scale-first"):
        report = json.loads((e.REPO/f"bench/edit/data/{name}.json").read_text())
        print(name, "| ms | link ms | misses / direct / preprocessed")
        for step in report["steps"]:
            for mode in ("gcc", "igcc", "igcc-core"):
                samples = [s for t in report["trials"] if t["step"] == step
                           for s in t["samples"] if s["mode"] == mode]
                if not samples:
                    continue
                e.require(len(samples) == report["rounds"], "missing samples")
                link = [s["link_ms"] for s in samples if s["link_ms"] is not None]
                counts = [sum(s["cache_delta"][k] for s in samples) for k in e.COUNTERS]
                print(f'{step:9} {mode:9} | {median(s["ms"] for s in samples):8.2f}'
                      f' | {median(link) if link else "-"} |', *counts)


def check(report):
    rounds, modes, trials = report["rounds"], report["modes"], report["trials"]
    inode_check = "noinode" in modes
    expected = e.mode_names("raw" in modes, inode_check)
    e.require(report["schema"] == 1 and modes == expected, "unknown protocol")
    if "cache_scope" in report:
        scope = "private-except-reuse" if inode_check else "private-dir-and-tempdir"
        e.require(report["cache_scope"] == scope and report.get("pch") is False,
                  "unexpected cache or PCH configuration")
    e.require(rounds >= 2 and rounds % 2 == 0 and len(trials) == rounds+1, "round count")
    for index, (group, order) in enumerate(zip(trials, e.schedule(modes, rounds)), 1):
        e.require(list(group) == order, "mode order")
        e.validate(group)
        base = group["none"]
        if "cache_scope" in report:
            e.require(report.get("planned_md") == base["cold"]["compilations"], "wrong -MD count")
        e.require(base["cold"]["compilations"] == base["warm"]["compilations"] >
                  base["conditional"]["compilations"] >= 2 and
                  base["undo"]["compilations"] == base["body"]["compilations"] == 1,
                  "unexpected rebuild scope")
        for step, row in base.items():
            expected = f'-h{index if step in ("conditional", "warm") else 0}-b{index if step == "body" else 0}'
            e.require(row["query"].endswith(expected), "wrong revision")
            for field in ("objects", "dependencies"):
                e.require(len(row[field]) == 64 and len(bytes.fromhex(row[field])) == 32, "invalid digest")
            for mode in modes:
                current = group[mode][step]
                e.require(all(math.isfinite(current[k]) for k in ("ms", "cpu_ms")), "invalid time")
                e.require((current["kib"] == 0 if mode == "none" else current["kib"] > 0), "cache size")
        for a, b in (("cold", "undo"), ("conditional", "warm")):
            e.require(base[a]["objects"] == base[b]["objects"] and
                      base[a]["dependencies"] == base[b]["dependencies"], "repeated outputs differ")
        e.require(len({base[s]["objects"] for s in e.STEPS}) == 3, "edits did not change objects")


def summarize(report):
    check(report)
    if "cache_scope" not in report:
        print("Legacy run: CCACHE_TEMPDIR was shared across trials. Header hashes may be warm.")
    trials = report["trials"][1:]
    if "noinode" in report["modes"]:
        print("Inode index on cold step, KiB (before, after), distinct pairs")
        for mode in ("depend", "noinode", "reuse"):
            rows = [trial[mode]["cold"] for trial in trials]
            pairs = {(r["inode_before_kib"], r["inode_kib"]) for r in rows}
            print(mode, sorted(pairs))
            if mode != "noinode" and any(not end for start, end in pairs):
                print("No inode index detected in some runs. Check filesystem support.")
    print("step / mode | wall ms | CPU ms | vs depend (paired) | faster | median KiB | miss / direct / cpp")
    for step in e.STEPS:
        for mode in report["modes"]:
            rows = [trial[mode][step] for trial in trials]
            elapsed, cpu, kib = (median(row[k] for row in rows) for k in ("ms", "cpu_ms", "kib"))
            ratios = [row["ms"]/t["depend"][step]["ms"] - 1 for row, t in zip(rows, trials)]
            counts = [sum(row["counters"][k] for row in rows) for k in e.COUNTERS]
            print(f"{step:11} {mode:6} | {elapsed:7.2f} | {cpu:7.2f} | {median(ratios):+7.2%} "
                  f"| {sum(v < 0 for v in ratios)}/{len(ratios)} | {kib:.0f} |", *counts)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, nargs="?", help="new experiment JSON (default: prior releases)")
    args = parser.parse_args()
    if args.report:
        summarize(json.loads(args.report.read_text()))
    else:
        history()
