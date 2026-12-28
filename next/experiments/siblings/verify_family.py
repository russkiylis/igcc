#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recompute the results, including the deliberately inefficient partial match."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import importlib.util
import guard
from bench import HERE, build_test, digest, require

spec = importlib.util.spec_from_file_location("siblings_source", HERE/"generate.py")
generate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generate)

RESULTS = HERE/"results"
BUILDS = {"full9": (9, 8), "full17": (17, 16), "full33": (33, 32), "partial": (9, 2)}
INPUTS = ["small", "objects", "guard", *BUILDS]
EMPTY = digest(b"")


def sha(v):
    return isinstance(v, str) and len(v) == 64 and not set(v) - set("0123456789abcdef")


def positive(v):
    return type(v) is int and v > 0


def raw(root, name):
    return gzip.decompress((root/(name+".json.gz")).read_bytes())


def signature(row):
    return {k: row[k] for k in ("status", "obj", "deps", "stderr")}


def successful(row):
    require(row["status"] == 0 and all(sha(row[k]) for k in ("obj", "deps", "stderr")), "object")


def compare_tool(data, tool):
    info = (HERE.parents[1]/"results/validation/amd64/build-info").read_text().splitlines()
    ref, = (s.split()[0] for s in info if s.endswith("  cc1plus"))
    require(data["reference"] == dict(target="x86_64-linux-gnu", cc1plus=ref) and
            data.get("compiler", data.get("tool")) == dict(target="x86_64-linux-gnu", cc1plus=tool)
            and sha(tool) and tool != ref, "wrong compiler")


def verify_guard(data):
    require(data["script"] == digest((HERE/"guard.py").read_bytes()), "guard source")
    require(set(data["profiles"]) == set(guard.PROFILES)
            and set(data["negative"]) == set(guard.NEGATIVES), "missing cases")
    refused = matched = 0

    def outcome(row, status):
        require("different" not in row and "expected" not in row, "recorded mismatch")
        x = row["candidate"]
        require(x["status"] == status and sha(x["stderr"]), "status")
        if status == 125:
            require(x["obj"] is x["deps"] is None and x["stderr"] != EMPTY, "refusal")
        else:
            require(x == row["direct"] == row["released"], "product mismatch")
            if status:
                require(x["obj"] is None and x["stderr"] != EMPTY, "error output")
            else:
                successful(x)

    for rows in data["profiles"].values():
        require(len(rows) == len(guard.VARIANTS), "incomplete profile")
        for row, (name, _, status) in zip(rows, guard.VARIANTS):
            require(row["file"] == name, "wrong source")
            outcome(row, status)
            if name == "warning.cpp":
                require(row["candidate"]["stderr"] != EMPTY, "missing warning")
            refused += status == 125
            matched += status != 125
        require(rows[0]["candidate"] == rows[3]["candidate"] == rows[-1]["candidate"], "recovery")
        require(rows[0]["candidate"]["obj"] != rows[1]["candidate"]["obj"], "filename")
    for name, row in data["negative"].items():
        require(row["direct"] == row["released"] and row["reason"] == guard.NEGATIVES[name][-1], "guard")
        successful(row["direct"])
        outcome(row, 125)
        refused += 1
    print(f"requests: {matched} matched, {refused} refused")


def order(row, i):
    require(row["order"] == (["family", "direct"] if i % 2 else ["direct", "family"]), "order")
    for tag in row["order"]:
        require(positive(row[tag]["ns"]), "time")


def times(data):
    return [median(pair[side]["ns"] for pair in data["rounds"])/1e9 for side in ("direct", "family")]


def settings(data, jobs):
    require(data["jobs"] == jobs and data["pch"] is False and data["unity"] is False
            and len(data["rounds"]) == 4, "benchmark settings")


def verify_serial(data, mode, n):
    settings(data, 1)
    require(data["mode"] == mode and sha(data["headers"]) and len(set(data["source"])) == n
            and all(sha(v) for v in data["source"]), "inputs")
    ref = [signature(item) for item in data["reference_units"]]
    require(len(ref) == n and len({unit["obj"] for unit in ref}) == n, "reference objects")
    for unit in ref:
        successful(unit)
    for i, row in enumerate(data["rounds"]):
        order(row, i+1)
        for side in row["order"]:
            result = row[side]
            require([signature(v) for v in result["units"]] == ref
                    and all(positive(v["ns"]) for v in result["units"]), "serial mismatch")
            setup = result.get("setup_ns", 0)
            require(setup + sum(v["ns"] for v in result["units"]) <= result["ns"], "serial cost")
        require(all(positive(row["family"][key]) for key in ("setup_ns", "rss_kib", "tokens")), "setup")


def verify_events(row, names):
    events = row["events"]
    require(sorted(event["file"] for event in events) == names, "missing or repeated compilation")
    lanes = set()
    cost = {0: 0, 1: 0}
    for e in events:
        lane = e["lane"]
        require(lane in cost and e["obj"] == row["products"][e["file"]]["obj"], "wrong output")
        require(all(positive(e[k]) for k in ("frontend_ns", "assemble_ns", "compile_ns", "maxrss_kib"))
                and e["compile_ns"] == e["frontend_ns"] + e["assemble_ns"], "compilation time")
        if lane not in lanes:
            require(positive(e["setup_ns"]) and positive(e["rss_kib"]), "no setup")
            cost[lane] += e["setup_ns"]
            lanes.add(lane)
        else:
            require("setup_ns" not in e and "rss_kib" not in e, "extra setup")
        cost[lane] += e["compile_ns"]
    require(lanes == {0, 1} and max(cost.values()) <= row["ns"], "overlapping work on same slot")


def verify_build(data, units, count):
    settings(data, 2)
    require(data["units"] == units and data["eligible"] == count, "workload size")
    with TemporaryDirectory() as tmp:
        project = build_test.fixture.Project(Path(tmp)/"project", "qt", units)
        require(project.create() == data["fixture"], "wrong inputs")
        names = sorted(p.name for p in project.path.glob("channel*.cpp"))
        answer = project.expected()
    ref = data["released"]
    require(positive(ref["ns"]) and ref["result"] == answer and sha(ref["binary"])
            and not ref["events"], "released build")
    require(sorted(ref["products"]) == names and len(names) == units - 1, "channel list")
    require(set(ref["extra"]) == {"CMakeFiles/edit.dir/main.cpp.o",
                                 "CMakeFiles/edit.dir/edit_autogen/mocs_compilation.cpp.o"}
            and all(sha(d) for d in ref["extra"].values()), "main or AUTOMOC")
    rows = list(ref["products"].values())
    require(all(sha(p["obj"]) and sha(p["deps"]) and p["count"] > 100 for p in rows)
            and len({p["obj"] for p in rows}) == len({p["deps"] for p in rows}) == len(names),
            "object or dependencies")
    for i, r in enumerate(data["rounds"]):
        order(r, i)
        for key in ("products", "extra", "binary", "result"):
            require(r["direct"][key] == ref[key] == r["family"][key], key + " mismatch")
        require(not r["direct"]["events"], "direct run used experimental path")
        verify_events(r["family"], names[:count])


def verify_units(index, source, banner=False, large=False, nested=False):
    ids = index["build"]
    filenames = {"lex.cc", "parser.cc", "macro.cc", "files.cc", "mkdeps.cc"}
    require(set(ids) == filenames | {"compiler.profdata", "cc1plus"}
            and all(sha(v) for v in ids.values()), "compiler units")
    if source:
        with TemporaryDirectory() as tmp:
            generate.generate(source, Path(tmp), banner=banner, large=large, nested=nested)
            for filename in filenames:
                require(digest((Path(tmp)/filename).read_bytes()) == ids[filename], "source mismatch")


def verify(root, source=None):
    idx = json.loads((root/"identity.json").read_text())
    require(idx["format"] == 1 and idx["bolt"] is False and idx["cpus_allowed"] == 2, "host settings")
    require(idx["reports"] == {k+".json.gz": digest(raw(root, k)) for k in INPUTS}, "report identity")
    require(idx["scripts"] == {k+".py": digest((HERE/(k+".py")).read_bytes())
                               for k in ("guard", "bench", "clean", "client")}, "measurement scripts")
    verify_units(idx, source)
    docs = {name: json.loads(raw(root, name)) for name in INPUTS}
    for name, doc in docs.items():
        require(doc["format"] == 1, "format")
        compare_tool(doc, idx["build"]["cc1plus"])
        if name == "guard":
            verify_guard(doc)
            continue
        if name in BUILDS:
            verify_build(doc, *BUILDS[name])
        else:
            verify_serial(doc, *{"small": ("small", 3), "objects": ("qt", 8)}[name])
        a, b = times(doc)
        print(f"{name}: {a:.3f} -> {b:.3f} s, {a/b:.3f}x")
    require(docs["partial"]["released"]["binary"] == docs["full9"]["released"]["binary"], "partial")
    return docs


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=RESULTS)
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    verify(args.root, args.source)
