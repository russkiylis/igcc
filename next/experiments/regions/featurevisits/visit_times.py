#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recompute public counters for the two-visit rule."""
import json
from pathlib import Path

from verify_visits import SIDES, count, need
from results import summarize

# Observations for this exact fixture. Lookup never imports the timing table.
EXPECTED = {"datestring-token": (3, 40, 42), "datestring": (2, 41, 43),
            "filesystemwatcher-token": (1, 43, 46), "permissions-token": (1, 40, 40),
            "filesystemwatcher": (0, 44, 47)}
SELECTION = {2: ["datestring-token", "datestring"],
             12: ["datestring-token", "filesystemwatcher-token", "permissions-token", "filesystemwatcher"]}


def main():
    data = json.loads(Path(__file__).with_name("results.json").read_bytes())
    need([x["jobs"] for x in data] == list(SELECTION), "missing run")
    for run in data:
        need(count(run["extension_ns"]) and run["extension_ns"] > 0
             and run["pairs"] == 2 and run["extra"] == 90 and run["keys"] == 33
             and [m["edit"] for m in run["cases"]] == SELECTION[run["jobs"]], "different fixture")
        print("jobs", run["jobs"], "one-time extension ms", round(run["extension_ns"]/1e6, 3))
        for item in run["cases"]:
            changed, first, second = EXPECTED[item["edit"]]
            need(count(item["changed"]) and item["changed"] == changed, "changed object count")
            print(item["edit"], *summarize(item, SIDES, (0, first, second), run["pairs"]))


if __name__ == "__main__":
    main()
