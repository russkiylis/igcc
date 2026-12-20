#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure the decisions of the original x86 function attribute hook on Qt."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path

from amd64 import HERE, load, quick, require, run_pair

FIELDS = "calls hits slow active direct matching bound opt def same single clean clone unchanged".split()


REUSE = "slow eligible filled hits differences direct".split()


def verify_reuse(c):
    require(c.keys() == set(REUSE) and all(type(n) is int and n >= 0 for n in c.values()), "reuse counters")
    require(c["slow"] >= c["eligible"] >= c["filled"] >= c["hits"] >= c["direct"]
            and not c["differences"], "counterfactual validation failed")


def valid(c):
    require(c.keys() == set(FIELDS) and all(type(n) is int and n >= 0 for n in c.values()), "fields")
    require(c["calls"] >= c["hits"] + c["slow"] and c["slow"] >= c["active"] >= c["matching"]
            >= c["bound"] >= c["opt"] >= c["same"] >= c["clean"], "attribute counts")
    require(c["matching"] >= c["direct"] and all(c[k] <= c["opt"]
            for k in ("def", "single", "clone", "unchanged")), "subsets")


def parse(data, shadow=False):
    tag = b"igcc-x86-check-v1 " if shadow else b"igcc-ix-v1 "
    rows = [s for s in data.splitlines(keepends=True) if s.startswith(tag)]
    require(len(rows) == 1, "meter")
    result = dict(zip(REUSE if shadow else FIELDS, map(int, rows[0].split()[1:]), strict=True))
    (verify_reuse if shadow else valid)(result)
    return result, data.replace(rows[0], b"")


def verify_build(control, candidate, name):
    require(control == load(HERE.parent/"members/result.json")["builds"]["control"], "control")
    require(name == candidate["variant"] and name in ("ixprobe", "ixshadow", "ixreuse")
            and candidate["patch"] == quick.digest(HERE/(name + ".patch"))
            and candidate["cc1plus"] != control["cc1plus"] and candidate["jobs"] == control["jobs"]
            and candidate["manifest"] == control["manifest"], "candidate")
    require(all(candidate["base"][k] == v for k, v in control["base"].items()) and
            candidate["base"]["src/gcc/config/i386/i386-options.cc"] ==
            "8ec8f8e24765e49104e897ea917e4a18cee3953b73f1405145fec52647221a69", "source")


    if name != "ixprobe":
        require(candidate["base"]["build/gcc/gt-i386-options.h"] ==
                "d2d86737834e9f038f7475b3d4fd3cbd7154ed9e6fa7f43f85c3f3f407fa04e4"
                and candidate["generated"] == {"gt-i386-options.h":
                "2c4e9dec66dc0cd8bddfd8984e9a7c4354e2f8c57cc4aa4cdc5753441f9149dc"}, "GGC roots")


def check(data, name="ixprobe"):
    verify_build(data["control"], data[name], name)
    expected = {case["id"]: case["object_sha256"] for case in load(quick.LIST)["cases"]}
    require(data["rows"].keys() == expected.keys() and
            data["archive_sha256"] == load(quick.BASE/"quick.json")["archive_sha256"], "Qt archive")
    total = Counter()
    for key, row in data["rows"].items():
        (valid if name == "ixprobe" else verify_reuse)(row["counters"])
        require(row["control"] == row[name] == expected[key], "object")
        total.update(row["counters"])
    require(total["calls" if name == "ixprobe" else "hits"] > 0, "empty experiment")
    return dict(total)


def timing(folder):
    from check_filter import check_paired
    probe, shadow = [load(folder / f"ix-{tag}.json") for tag in ("count", "shadow")]
    check(probe)
    counts = check(shadow, "ixshadow")
    for key, row in probe["rows"].items():
        require(row["counters"]["slow"] == shadow["rows"][key]["counters"]["slow"], key)
    obj, series, qt = [load(folder / f"ixreuse-{tag}.json") for tag in ("build", "syntax", "screen")]
    control = probe["control"]
    verify_build(control, obj, "ixreuse")
    from system import check as check_system
    stock = load(folder/"exp3-edges-60.json")["compilers"]["cc1plus"][0]
    check_system(load(folder/"ix-system.json"), {"cc1plus": [stock, obj["cc1plus"]]})
    require(obj["base"] == shadow["ixshadow"]["base"]
            and len({obj["cc1plus"], shadow["ixshadow"]["cc1plus"], probe["ixprobe"]["cc1plus"]}) == 3,
            "mixed instrumented and timed binaries")
    same = load(HERE.parent/"fold/data/again-syntax.json")
    score, real = check_paired(control, "ixreuse", obj, series, same, qt)
    print(counts, score["metrics"], real["median_seconds"], real["speedup"])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("result", type=Path)
    p.add_argument("--run", type=Path)
    p.add_argument("--archive", type=Path)
    p.add_argument("--shadow", action="store_true")
    p.add_argument("--screen", action="store_true")
    args = p.parse_args()
    name = "ixshadow" if args.shadow else "ixprobe"
    if args.run:
        require(args.archive, "missing Qt archive")
        switch = "IGCC_X86_OBSERVE" if args.shadow else "IGCC_IX_COUNTS"
        run_pair(args, name, switch, verify_build, lambda data: parse(data, args.shadow))
    print(check(load(args.result), name))
    if args.screen:
        timing(args.result.parent)
