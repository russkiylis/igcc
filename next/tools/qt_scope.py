#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure the same Qt edits with all targets and with just the affected applications."""
from argparse import ArgumentParser
from collections import defaultdict
import json
import os
from pathlib import Path
import re
from statistics import median
from subprocess import run
import sys

from qt_build import BENCH, compare, inputs, require, save, sha
import edits

ROOT = "qtdeclarative/examples/quickcontrols/"
TARGETS = [ROOT+"gallery/galleryexample", ROOT+"contactlist/contactlistexample"]
ORDER = ("all", "selected", "selected", "all")
STEPS = ("cpp", "qml", "header")
EXPECTED = {"cpp": (1, 0), "qml": (2, 0), "header": (10, 1)}


def check_block(report, scope, drivers):
    key = "triples" if drivers == edits.ALL else "pairs"
    require(report["project"] == "real" and report["rounds"] == 6 and key in report
            and report["target"] == ("all" if scope == "all" else TARGETS), "scope or rounds")
    edits.verify(report)
    seen = {}
    for row in report[key]:
        step = row["step"]
        for s in row["samples"]:
            require(re.fullmatch("[0-9a-f]{64}", s["sha256"]), "invalid log hash")
            if step not in EXPECTED:
                continue
            count, target = EXPECTED[step]
            objs = s["objects"]
            require(len(objs) == len(set(objs)) == count
                    and all(p.startswith(ROOT) and p.endswith(".o") and ".." not in p.split("/") for p in objs)
                    and s["links"] == ["CXX executable "+TARGETS[target]], "unexpected jobs")
            require(seen.setdefault(step, objs) == objs, "variable object set")
    return seen


def summarize(blocks, drivers):
    require(len(blocks) == len(ORDER), "incomplete order")
    tasks = None
    groups = defaultdict(list)
    for report, scope in zip(blocks, ORDER):
        check = check_block(report, scope, drivers)
        if tasks is None:
            tasks = check
        require(check == tasks, "different objects between scopes")
        for row in report["triples" if drivers == edits.ALL else "pairs"]:
            step = row["step"]
            if step == "restore":
                continue
            for sample in row["samples"]:
                kind = step if step in STEPS else "unchanged"
                groups[scope, sample["driver"], kind].append(sample["ms"])
    for scope in ("all", "selected"):
        for driver in drivers:
            times = [groups[scope, driver, step] for step in ("unchanged", *STEPS)]
            require(list(map(len, times)) == [4, 12, 12, 12], "sample counts")
            print(scope, driver, *[round(median(t)/1000, 4) for t in times])
    return groups


def collect(path, tools, drivers, summaries):
    require(os.geteuid() and not path.exists() and (Path("src")/"qtbase/CMakeLists.txt").is_file(),
            "use an isolated, disposable Qt tree and a new report")
    sources = edits.sources("real")
    for d in drivers:
        env, _, identity = inputs(tools, d, 10)
        require(identity == json.loads(summaries[d].read_bytes())["package"], "different compiler")
        require(all((Path("real-"+d)/p).is_file() for p in TARGETS), "missing applications")
    blocks = []
    for i, scope in enumerate(ORDER):
        dest = path.with_name(path.stem+"-"+str(i)+"-"+scope)
        cmd = [sys.executable, "-B", "-u", BENCH/"edits.py", "real", dest, "--rounds", "6"]
        if drivers == edits.ALL:
            cmd.append("--clang")
        if scope == "selected":
            for target in TARGETS:
                cmd.extend(["--target", target])
        print("block", i, scope, flush=True)
        run(cmd, env=env, check=True)
        require(edits.sources("real") == sources, "sources not restored")
        block = json.loads((dest/"edits.json").read_bytes())
        check_block(block, scope, drivers)
        for row in block["triples" if drivers == edits.ALL else "pairs"]:
            for s in row["samples"]:
                name = str(row["round"])+"-"+row["step"]+"-"+s["driver"]+".log"
                require(s["sha256"] == sha(dest/name), "changed build log")
        blocks.append(block)
    return blocks


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    p.add_argument("--tools", type=Path, help="measure in this prepared Qt tree using the given tools")
    p.add_argument("--clang", action="store_true")
    a = p.parse_args()
    drivers = edits.ALL if a.clang else edits.GNU
    summaries = {k: a.report.parent/("real-"+k+"-summary.json") for k in drivers}
    compare(list(summaries.values()))
    for f in summaries.values():
        d = json.loads(f.read_bytes())
        require(d["jobs"] == 10 and d["target"] == "all" and d["timing"]["object_count"] == 8691,
                "wrong full build")
    meta = dict(schema=1, script=sha(BENCH/"edits.py"), builds={d: sha(f) for d, f in summaries.items()})
    if a.tools:
        blocks = collect(a.report, a.tools, drivers, summaries)
        summarize(blocks, drivers)
        save(a.report, dict(meta, blocks=blocks))
    else:
        data = json.loads(a.report.read_bytes())
        blocks = data.pop("blocks")
        require(data == meta, "changed inputs")
        summarize(blocks, drivers)


if __name__ == "__main__":
    main()
