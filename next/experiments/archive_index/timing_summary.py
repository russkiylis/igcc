#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify a full writer run on the benchmark host. Return only durations in milliseconds."""
from argparse import ArgumentParser
from contextlib import redirect_stdout
import gzip
from io import StringIO
import json
from pathlib import Path
from statistics import median

import verify_writers as v
from verify_writers import HERE, c, need, qt, schedule

SUMMARY = HERE / "linked" / "milliseconds.json"


def order(mode):
    return [pair for group in schedule.ORDERS[mode] for pair in group]


def validate(rows, mode):
    need(type(rows) is list and len(rows) == len(order(mode)), "incomplete timing series")
    for row in rows:
        need(type(row) is list and len(row) == 4 and
             all(type(n) is int and 0 < n < 3_600_000 for n in row), "duration in ms")
        clean, edits, archive, later = row
        need(archive < edits and later < edits, "overlapping or missing steps")


def extract(data, host, mode, archive=None):
    # Reject changed inputs, tools, schedules or products before computing any summaries.
    with redirect_stdout(StringIO()):
        ref = c.reference(False)
        v.validate(data, mode, host, ref, c.engines(ref), v.changes(ref, archive))
    rows = []
    for run in data["runs"]:
        clean, edits, _ = qt.totals(run)
        later = sum(step["ns"] for step in run["steps"][3:])
        libraries = [step["edges"][qt.LIB] for step in run["steps"][1:]]
        rows.append([round(clean / 1e6), round(edits / 1e6),
                     sum(end - start for start, end in libraries), round(later / 1e6)])
    validate(rows, mode)
    return rows


def metrics(rows, mode):
    validate(rows, mode)
    groups = {}
    for pair, row in zip(order(mode), rows, strict=True):
        groups.setdefault("/".join(pair), []).append(row)
    return {key: [median(col)/1000 for col in zip(*group, strict=True)]
            for key, group in groups.items()}


def read(path=SUMMARY):
    reports = json.loads(path.read_bytes())
    need(set(reports) == set(schedule.ORDERS), "incomplete study")
    with gzip.open(HERE / "linked/results/pilot.json.gz") as f:
        need(reports["pilot"] == extract(json.load(f), "amd", "pilot"), "pilot data changed")
    return {key: metrics(rows, key) for key, rows in reports.items()}


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--host", choices=c.HOSTS, default="amd")
    cli.add_argument("--mode", choices=schedule.ORDERS)
    cli.add_argument("--input", type=Path)
    cli.add_argument("--archive", type=Path)
    args = cli.parse_args()
    if args.input is not None and args.mode is not None:
        with gzip.open(args.input) as src:
            data = json.load(src)
        print(json.dumps(extract(data, args.host, args.mode, args.archive), separators=(",", ":")))
    elif any((args.input, args.mode, args.archive)) or args.host != "amd":
        cli.error("supply --mode and --input together to summarize a local run")
    else:
        for k, times in read().items():
            print(k, times)
