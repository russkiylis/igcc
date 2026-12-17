#!/usr/bin/env python3
"""Replay source changes and check each recorded build without running a compiler."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import random
import statistics
import tempfile

from fixture import Project
from run import MODES, OVERRIDES, STEPS, RESET, expected_objects

# Historical data can still be checked, but mixed PCH modes never enter a comparison.
HISTORICAL_PCH = ("gcc-pch", "igcc-pch", "gcc-both", "igcc-both")


def require(condition, label):
    if not condition:
        raise ValueError(label)


def check(doc, *, root):
    qt = doc["kind"] == "qt"
    modes = list(doc["modes"])
    legacy = doc["schema"] == 1
    accepted = (set(MODES) - {"igcc-nopipe", "igcc-nocache", "clang"} | set(HISTORICAL_PCH)
                if legacy else set(MODES))
    require(doc["schema"] in (1, 2) and set(modes) <= accepted and modes, "schema/modes")
    require(doc["jobs"] > 0 and doc["rounds"] > 0 and doc["batch"] >= 2, "flags")
    for key, config in doc["modes"].items():
        cc = "ig++" if key.startswith("igcc") else "g++"
        if key == "clang":
            cc = "clang++-19"
            require(config.get("compiler_id") == "Clang" and config["compiler"].startswith("19.")
                    and ("clang version " + config["compiler"]) in doc["tools"].get(cc, ""),
                    "Clang identity")
        else:
            require(config.get("compiler_id", "GNU") == "GNU", "GNU identity")
        flags = config["options"]
        require(config["configure_ms"] > 0 and config["compiler"] and
                [f for f in flags if f.startswith("-DCMAKE_CXX_COMPILER=")] == [
                    "-DCMAKE_CXX_COMPILER=/usr/bin/"+cc] and
                "-DCMAKE_BUILD_TYPE="+doc["config"] in flags, "CMake configuration")
        if doc.get("linker", "mold") == "mold":
            require("-DCMAKE_LINKER_TYPE=MOLD" in flags and config.get("elf_mold", legacy), "mold")
        pch = key.endswith(("-pch", "-both"))
        batch = doc["batch"] if key.endswith(("-batch", "-both")) else 0
        require("-DEDIT_BATCH="+str(batch) in flags, "unity size")
        if not legacy:
            for setting in ("CMAKE_DISABLE_PRECOMPILE_HEADERS=ON", "CMAKE_UNITY_BUILD=OFF",
                            "CMAKE_EXPORT_COMPILE_COMMANDS=ON", "EDIT_BATCH="+str(batch)):
                name = "-D"+setting.split("=")[0]
                require([f for f in flags if f.startswith(name)] == ["-D"+setting], name)
            require(config["overrides"] == OVERRIDES.get(key, {}), "unexpected driver overrides")
            require(config["compile_commands"] == len(expected_objects(
                "clean", (), doc["units"]-1, batch, qt)), "compilation units")
            require([f for f in flags if f.startswith("-DEDIT_PCH")] ==
                    (["-DEDIT_PCH=OFF"] if qt else []), "PCH disabled")
        if qt:
            require("-DEDIT_PCH="+("ON" if pch else "OFF") in flags, "PCH option")
            require(any(f.startswith("-DPLOT_HEADERS=") for f in flags) == ("QCustomPlot" in doc["tools"]),
                    "Qt workload")
        else:
            require(not pch, "unexpected PCH in scale")
    project = Project(root/"src", doc["kind"], doc["units"])
    require(project.create() == doc["initial_sha256"], "generated tree")
    steps = doc["steps"]
    require(steps and len(set(steps)) == len(steps) and set(steps) <= set(STEPS), "steps")
    plan = [(turn + 1, s) for turn in range(doc["rounds"]) for s in steps]
    if steps[0] != "clean":
        plan.insert(0, (0, "initial"))
    require(len(plan) == len(doc["trials"]), "incomplete experiment")
    rng = random.Random(42)
    orders = {}
    values = defaultdict(lambda: defaultdict(list))
    pch_sizes = {}
    for serial, ((turn, step), case) in enumerate(zip(plan, doc["trials"]), start=1):
        require([turn, serial, step] == [case["round"], case["revision"], case["step"]], "edit sequence")
        changed, hits = project.edit(step, serial)
        require(case["sources"] == changed and case["affected"] == len(hits), "edit inputs")
        require(case["expected"] == project.expected(), "checksum")
        if turn % 2 or not turn:
            order = list(modes)
            rng.shuffle(order)
            orders[step] = order
        else:
            order = list(reversed(orders[step]))
        require([x["mode"] for x in case["samples"]] == order, "paired order")
        for row in case["samples"]:
            label = row["mode"]
            require(row["observed"] == case["expected"] and row["round"] == turn and row["step"] == step,
                    "wrong output")
            require(all(isfinite(row[k]) and row[k] > 0 for k in ("ms", "cpu_ms", "max_child_rss_kib")),
                    "invalid time or memory")
            require((row["link_ms"] is None) == (step == "idle"), "link not recorded")
            if step != "idle":
                require(0 <= row["link_ms"] <= row["ms"] + 2, "link time")
            pch = label.endswith(("-pch", "-both"))
            batch = doc["batch"] if label.endswith(("-batch", "-both")) else 0
            objects = expected_objects(step, hits, project.n, batch, qt)
            require(row["objects"] == len(objects) and row["objects_sha256"] ==
                    sha256("\n".join(sorted(objects)).encode()).hexdigest(), "stale or unexpected object")
            if pch:
                if step in RESET:
                    pch_sizes[label] = row["pch_bytes"]
                require(row["pch_bytes"] == pch_sizes[label] > 0, "PCH size")
            else:
                require("pch_bytes" not in row, "unexpected PCH")
            count = 0
            if label in ("igcc", "igcc-batch", "igcc-nopipe", "gcc-cache"):
                count = len(objects)
            if label in ("igcc-pch", "igcc-both") and step in RESET:
                count = 2
            hits_count = count if step in ("undo", "warm") else 0
            stats = row["cache_delta"]
            require(stats["cache_miss"] == count-hits_count and
                    stats["direct_cache_hit"] + stats["preprocessed_cache_hit"] == hits_count and
                    all(v >= 0 for v in stats.values()), "unexpected cache state "+str((label, step, stats)))
            values[step][label].append(row["ms"])
    return {step: {m: statistics.median(v[m]) for m in modes if m not in HISTORICAL_PCH}
            for step,v in values.items()}


def verify(path):
    doc = json.loads(path.read_text())
    with tempfile.TemporaryDirectory() as temporary:
        return check(doc, root=Path(temporary))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("files", nargs="+", type=Path)
    args = p.parse_args()
    for path in args.files:
        print(path.name)
        table = verify(path)
        print("ms", *next(iter(table.values())))
        for step, row in table.items():
            print(step, *(round(x, 1) for x in row.values()))
