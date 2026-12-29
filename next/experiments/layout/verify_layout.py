#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cross-check the five paired compiler comparisons. No local toolchain needed."""
from pathlib import Path
from statistics import median
import gzip
import json
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"seen"))
from verify_seen import compiler, digest, positive, products, require, separate, sha, tasks, prefixes
from time_seen import SPEC

SUBSET = ("lexer", "main", "messagemanager", "tasks")
CASES = (*SUBSET, "addkitoperation", "findkeyoperation", "getoperation", "rmdeviceoperation")
ALL = (*CASES, "main-debug")
TOOLS = ("train", "optimize", "../../editor/build", "../../editor/combine.mk",
         "../../tools/standard.cc", "../seen/separate.py", "../siblings/tune")


def identity(where):
    return json.loads((HERE/where/"results/identity.json").read_text())


def compare(label, data, expected, names, n, seen):
    require(data["format"] == 1 and data["jobs"] == 1 and data["rounds"] == n
            and set(data["cases"]) == set(names), "benchmark shape")
    require(data["qt"] == tasks.PIN and data["sources"] == prefixes.ARCHIVE_SHA
            and data["script"] == digest((HERE.parent/"seen/separate.py").read_bytes())
            and data["workload"] == SPEC.identities()["pass_cost/observe.py"], "input scripts")
    require(data["compiler"] == {k:compiler(v) for k,v in expected.items()}, "wrong toolchain")
    metrics = {}
    wins = 0
    for name in names:
        item = data["cases"][name]
        products(item["products"], expected)
        source = (item["input"], item["flags"])
        require(all(map(sha, source)) and source == seen.setdefault(name, source), "input changed")
        rows = item["times"]
        require(len(rows) == n, "round count")
        for i, row in enumerate(rows):
            require(row["order"] == separate.order(i) and
                    set(row) == {"order", *(s+"_"+k for s in separate.SIDES for k in ("wall","cpu"))}
                    and all(positive(v) for k,v in row.items() if k != "order"), "clock or order")
        wins += sum(r["leaves_wall"] < r["original_wall"] for r in rows)
        metrics[name] = [median(r["original_wall"] for r in rows) / 1e6,
                         median(r["leaves_wall"] for r in rows) / 1e6,
                         *[median(r["leaves_"+m] / r["original_"+m] for r in rows)-1
                           for m in ("wall","cpu")]]
    ratios = [t[2] for t in metrics.values()]
    print(f"{label:11} {wins:2}/{n*len(names):2}  {min(ratios):+.2%} .. {max(ratios):+.2%}")
    if label == "lab2":
        for name in sorted(metrics):
            a,b,wall,cpu = metrics[name]
            print(f"  {name:20} {a:7.1f} {b:7.1f} ms  {wall:+.2%}  {cpu:+.2%}")
    return metrics


def verify():
    old = identity("../../launch")
    search = identity("../search")["resolved"]
    leaves = identity("../seen")["leaves"]
    info = identity(".")
    units = {**old["units"], "files.cc":search["unit"], "cp-gimplify.cc":leaves["unit"]}
    require(info["format"] == 1 and info["units"] == units and
            info["profdata"] == old["profdata"] and info["old_profile"] == old["fdata"], "compiler inputs")
    require(info["inputs"] == {k:digest((HERE/k).read_bytes()) for k in TOOLS}, "build recipe")
    for field, filename in (("profile","../../editor/rebuild"), ("jsoncpp","train"), ("old_profile","train")):
        require(sha(info[field]) and info[field] in (HERE/filename).read_text(), "profile input")
    series = {
        "native": (search["compiler"], info["before"], SUBSET, 4),
        "prior": (info["resolved_tuned"], info["prior"], SUBSET, 8),
        "comparison": (old["cc1plus"], info["prior"], CASES, 4),
        "refresh": (info["prior"], info["cc1plus"], SUBSET, 4),
        "lab2": (old["cc1plus"], info["cc1plus"], ALL, 8),
    }
    require(set(info["reports"]) == series.keys(), "comparison list")
    results, seen = {}, {}
    for name,(a,b,names,n) in series.items():
        raw = gzip.decompress((HERE/"results"/(name+".json.gz")).read_bytes())
        require(digest(raw) == info["reports"][name] and not re.search(rb"/(?:tmp|home|work|Users|Volumes)/",raw),
                "report digest or local paths")
        expected = {"exp2":old["reference"],"original":a,"leaves":b}
        require(len(set(expected.values())) == 3, "expected distinct compilers")
        results[name] = compare(name, json.loads(raw), expected, names, n, seen)
    return results


if __name__ == "__main__":
    verify()
