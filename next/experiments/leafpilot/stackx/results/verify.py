#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the clean builds before computing elapsed and CPU time changes."""
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]/"heap"))
from check_headroom import DISCOVERY, HELD_OUT, check_arms, check_samples, require

EXP2 = "ab9964d15bd4456932677cda84ece4db71acb7e898d151610fdbc2aab0d1413c"
PILOT3 = "5f60f6eaabf1899fbde0c39d7a2d21a497fc0e5c1772598edc4b41b834e761b2"
PRE = ("f837e26e53170c758acaf516fcb81214d4744e1cb7a938ed70270cba93334c46",
       "287f9fcf41a64c9b644dc37e3bfe60ffcb451afec8e0f14bded307e1ae93be48")
POST = ("64e80915489a159db56352e31213b180b62bab914e65adb7aa1668c9e49e36c0",
        "f4166ae100c9baeb11ec8a91c4baff0bb4ce11cdc4d65318f13eb359b619eaa5")
# name -> (control, trial), installed control, separate memory pass
RUNS = {
    "untuned": (PRE, False, True),
    "installed": ((EXP2, POST[1]), True, True),
    "matched": (POST, False, False),
    "pilot3": ((PILOT3, POST[1]), False, False),
    "repeat": ((PILOT3, POST[1]), False, False),
}


def load(name):
    return json.loads((HERE/(name+".json")).read_bytes())


def lua(name, data):
    images, installed, capacity = RUNS[name]
    labels = ["base", "trial"]
    names = DISCOVERY + HELD_OUT
    keys = {"format", "defaults", "images", "gc", "jobs", "names", "observed",
            "results", "sampled", "stock"}
    require(set(data) == keys and type(data["format"]) is int and data["format"] == 1
            and type(data["jobs"]) is int and data["jobs"] == 12
            and data["stock"] is installed and data["names"] == names
            and data["images"] == dict(zip(labels, images, strict=True))
            and data["defaults"] == {"expand": 100, "heapsize": 262144}
            and all(type(v) is int for v in data["defaults"].values())
            and data["observed"] is None and data["gc"] == {}, "wrong compiler or workload")
    if capacity:
        check_samples(data["sampled"], labels, names)
    else:
        require(data["sampled"] == {}, "unplanned sampling")
    groups = check_arms(data["results"], labels, names, data["jobs"])
    # Keep both times from each build together. Rows are A/B, then B/A.
    def timings(arm):
        return [arm["total_ns"], sum(row[1] for row in arm["rows"])]
    return [timings(a) + timings(b) for a, b in zip(*groups.values(), strict=True)]


INPUTS = "ce48247c853aacdf316fe97f36786c73413e48b0bb3fdf32a163a2dd4409e618"


def linked(data):
    require(type(data) is list and len(data) == len(LINKS), "incomplete linked runs")
    for row, (opt, control) in zip(data, LINKS, strict=True):
        images = [EXP2 if control == "igcc-0.5.0~exp2" else POST[0], POST[1]]
        require(set(row) == {"pairs", "control", "images", "opt", "inputs", "outputs"}
                and row["inputs"] == INPUTS and type(row["outputs"]) is str
                and len(row["outputs"]) == 64 and set(row["outputs"]) <= set("0123456789abcdef")
                and type(row["opt"]) is int and row["opt"] == opt
                and row["control"] == control and row["images"] == images,
                "wrong compiler or options")
        summary(row["pairs"])


def summary(rows):
    require(type(rows) is list and len(rows) == 2
            and all(type(r) is list and len(r) == 4
                    and all(type(v) is int and 0 < v < 2**63 for v in r) for r in rows),
            "two pairs of positive wall and CPU nanoseconds required")
    times = [median(r[i] for r in rows) / 1e9 for i in range(4)]
    return times, [1 - times[i+2] / times[i] for i in range(2)]


def show(name, rows):
    (wall, cpu, new_wall, new_cpu), (elapsed, charged) = summary(rows)
    print(name, f"{wall:.3f} -> {new_wall:.3f} s, {elapsed:+.2%} saved, "
                f"CPU {cpu:.3f} -> {new_cpu:.3f} s, {charged:+.2%} saved")


LINKS = [(2, "igcc-0.5.0~exp2"), (0, "igcc-0.5.0~exp2"), (2, "matched")]


def main():
    for name in RUNS:
        data = load(name)
        show(name, lua(name, data))
        if data["sampled"]:
            values = [data["sampled"][side][0]/1024 for side in ("base", "trial")]
            print(f"  sampled peak anonymous MiB {values[0]:.1f} -> {values[1]:.1f}")
    runs = load("linked")
    linked(runs)
    for row in runs:
        show(f"{row['control']} -O{row['opt']}", row["pairs"])


if __name__ == "__main__":
    main()
