#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay the nested-header evidence without running the compiler."""
from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import probe
from trial import TARGETS, digest, group, require, scan, unpack
from verify_creator import verify_group
from verify_family import EMPTY, compare_tool, order, positive, raw, sha, successful, times, verify_units

HERE = Path(__file__).resolve().parent
RESULTS = HERE/"results"
SAMPLES = dict(sdk=17, utils=8, cpp=8)


def check_probe(doc):
    require(doc["format"] == 1 and doc["script"] == digest((HERE/"probe.py").read_bytes())
            and set(doc["series"]) == set(probe.LEVELS), "probe setup")

    def outcome(item, name, expected):
        x = item["candidate"]
        require(item["name"] == name and x["status"] == expected and sha(x["stderr"]), "status")
        if expected == 125:
            require(x["obj"] is x["deps"] is None and x["stderr"] != EMPTY, "invalid refusal")
            return
        require(x == item["direct"] == item["released"], "different products")
        if not expected:
            successful(x)
            if name == "warn":
                require(x["stderr"] != EMPTY, "missing warning")
        else:
            require(x["obj"] is None and x["stderr"] != EMPTY, "invalid failed output")

    for rows in doc["series"].values():
        require(len(rows) == len(probe.STEPS), "missing requests")
        for item, (name, status) in zip(rows, probe.STEPS):
            outcome(item, name, status)
        require(rows[0]["candidate"] == rows[4]["candidate"] == rows[-1]["candidate"], "stale state")
        require(len({r["candidate"]["obj"] for r in rows[:4]}) == 4, "unexpected reuse")
    for tag in ("base_file", "debug"):
        require(len(doc[tag]) == 1, "extra request")
        outcome(doc[tag][0], "long_name", 125)
    print("44 requests across file switches: 24 matches including 3 errors, 20 refusals")


def check_full(doc, sdk, pairs=4):
    require(doc["format"] == 1 and doc["archive"] == sdk["archive"] and doc["compiler"] == sdk["compiler"]
            and doc["reference"] == sdk["reference"] and doc["eligible"] == 17 and doc["jobs"] == 2
            and doc["pch"] is doc["unity"] is False and len(doc["rounds"]) == pairs, "build settings")
    names = sorted(f["file"] for f in sdk["meta"]["files"])
    ref = doc["released"]
    require(sha(ref["binary"]) and sha(ref["help"]) and ref["help"] != EMPTY
            and not ref["events"] and positive(ref["ns"]), "released executable")
    objects = ref["objects"]
    require(len(objects) == 25 and sum(p.endswith("/mocs_compilation.cpp.o") for p in objects) == 2
            and all(sha(v["obj"]) and sha(v["deps"]) and v["count"] >= 2 for v in objects.values()),
            "object list")
    require(set(ref["archives"]) == {"lib/qtcreator/libsdktoolLib.a"}
            and all(sha(value) for value in ref["archives"].values()), "static library")
    for i, row in enumerate(doc["rounds"]):
        order(row, i)
        live = row["family"]
        for key in ("objects", "archives", "binary", "help"):
            require(row["direct"][key] == live[key] == ref[key], key+" mismatch")
        require(not row["direct"]["events"] and sorted(e["file"] for e in live["events"]) == names,
                "command coverage")
        costs = {}
        for event in live["events"]:
            target = "CMakeFiles/sdktoolLib.dir/" + event["file"] + ".o"
            require(event["target"] == target and event["obj"] == objects[target]["obj"]
                    and objects[target]["count"] > 100, "wrong target")
            lane = event["lane"]
            if lane not in costs:
                require(positive(event["setup_ns"]) and positive(event["rss_kib"]), "setup")
                costs[lane] = event["setup_ns"]
            else:
                require("setup_ns" not in event, "duplicate setup")
            require(positive(event["frontend_ns"]) and positive(event["assemble_ns"])
                    and event["ns"] == event["frontend_ns"] + event["assemble_ns"], "timing")
            costs[lane] += event["ns"]
        require(set(costs) == {0, 1} and max(costs.values()) <= live["ns"], "overlap")
    a, b = times(doc)
    print(f"sdktool cmake --build: {a:.3f} -> {b:.3f} s, {a/b:.3f}x")


def verify(root=RESULTS, archive=None, source=None):
    index = json.loads((root/"identity.json").read_text())
    require(index["format"] == 1 and index["cpus_allowed"] == 2 and index["bolt"] is False, "settings")
    require(index["scripts"] == {k+".py": digest((HERE/(k+".py")).read_bytes())
                                 for k in ("trial", "probe", "opportunities", "sdktool")}, "scripts")
    require(index["reports"] == {k+".json.gz": digest(raw(root, k)) for k in (*SAMPLES, "probe", "cmake")}, "reports")
    verify_units(index, source, banner=True, large=True, nested=True)
    docs = {k: json.loads(raw(root, k)) for k in (*SAMPLES, "probe", "cmake")}
    for doc in docs.values():
        compare_tool(doc, index["build"]["cc1plus"])
    check_probe(docs["probe"])
    for key, n in SAMPLES.items():
        meta = docs[key]["meta"]
        _, header, size = TARGETS[key]
        require((meta["size"], meta["header"]) == (size, header), "wrong group")
        require(verify_group(docs[key], key, n, 4, nested=True) == 0, "unexpected fallback")
    check_full(docs["cmake"], docs["sdk"])
    if archive:
        require(json.loads((HERE/"qtcreator.json").read_text()) == scan.report(archive), "archive groups")
        with TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            unpack(work, archive)
            for name, n in SAMPLES.items():
                _, meta = group(work, name, n)
                require(docs[name]["meta"] == meta, "reconstructed sample differs")
    return docs


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--archive", type=Path)
    cli.add_argument("--source", type=Path)
    args = cli.parse_args()
    verify(archive=args.archive, source=args.source)
