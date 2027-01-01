#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify a pair of compiler images across memory views and job counts."""
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from controls import SCENARIOS, check as check_control
from check_headroom import DISCOVERY, HELD_OUT, check_arms, check_samples, require

IMAGES = {
    "base": "315eed7fffa0a7464203b743253435c5284066f5a94c3a325a8bbc4d7fad00a9",
    "trial": "fcdc8f01ec11b08d6342822b7c20537a9646a7073db8025d4de37ea597f2ed98"
}
PILOT = {
    "base": "ab9964d15bd4456932677cda84ece4db71acb7e898d151610fdbc2aab0d1413c",
    "trial": "5f60f6eaabf1899fbde0c39d7a2d21a497fc0e5c1772598edc4b41b834e761b2"
}
HEAVY = ["settings","gui","utils","texteditor"]


def check(doc, *, monitored, parallel, pilot=False):
    require(not pilot or (parallel and not monitored), "pilot job or counters")
    names = DISCOVERY + HELD_OUT if parallel else HEAVY
    jobs = 12 if parallel else 4
    keys = {"format","names","defaults","images","jobs","results","sampled","gc","observed","stock"}
    require(set(doc) == keys and type(doc["format"]) is int and doc["format"] == 1
            and type(doc["jobs"]) is int and doc["jobs"] == jobs
            and doc["stock"] is parallel and doc["names"] == names
            and doc["images"] == (PILOT if pilot else IMAGES) and doc["defaults"] == {"expand":100, "heapsize":262144}
            and all(type(v) is int for v in doc["defaults"].values()), "different experiment")
    modes = list(IMAGES)
    if parallel:
        check_samples(doc["sampled"], modes, names)
    else:
        require(doc["sampled"] == {}, "unexpected capacity pass")
    if monitored:
        require(doc["observed"] == "gui" and type(doc["gc"]) is dict
                and set(doc["gc"]) == set(modes), "missing time reports")
        for name, pair in doc["gc"].items():
            require(type(pair) is list and len(pair) == 2
                    and all(type(v) is int and 0 <= v <= 210000 for v in pair)
                    and pair[1] > 0 and (pair[0] == 0) == (name == "trial"),
                    "explicit or ordinary collection control changed")
    else:
        require(doc["observed"] is None and doc["gc"] == {}, "unexpected time report")
    return check_arms(doc["results"], modes, names, jobs)


def report(stem, monitored=False, parallel=False, pilot=False):
    data = json.loads((HERE/(stem+".json")).read_bytes())
    groups = check(data, monitored=monitored, parallel=parallel, pilot=pilot)
    times = {}
    for key, arms in groups.items():
        wall = times[key] = median(a["total_ns"] for a in arms)
        cpu = median(sum(r[1] for r in a["rows"]) for a in arms)
        rss = max(r[2] for a in arms for r in a["rows"])
        print(stem, key, f"{wall/1e9:.3f} s, {cpu/1e9:.3f} s CPU, peak {rss//1024} MiB")
        if monitored:
            print("  GC wall ms, ordinary / explicit", *data["gc"][key])
        if parallel:
            kib, count = data["sampled"][key]
            print(f"  anonymous RSS {kib/1024**2:.3f} GiB, {count} samples")
    print(f"  wall {times['trial']/times['base']-1:+.2%}")


if __name__ == "__main__":
    controls = json.loads((HERE/"controls.json").read_bytes())
    for record, scenario in zip(controls, SCENARIOS, strict=True):
        print(check_control(record, scenario))
    report("heavy")
    report("visible", monitored=True)
    report("parallel", monitored=True, parallel=True)
    report("pilot3", parallel=True, pilot=True)
