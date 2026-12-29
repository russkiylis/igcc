#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recheck the preprocessor measurements, macro stress tests and complete GCC output comparisons."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import re

# Load the local source generator before the older harness adds its own search paths.
import generate
from edges import cases
from screen import HERE, ORDERS, SIDES, SYNTH, digest, prefixes, require, show

RESULTS = HERE/"results"
FILES = ("build", "generate.py", "buffers.inc", "../siblings/members.mk", "../once/engine.mk")
NAMES = ("macro-heavy", "settings.cpp", "messagemanager.cpp", "lexer")
EMPTY = digest(b"")


def sha(s):
    return isinstance(s, str) and bool(re.fullmatch("[a-f0-9]{64}", s))


def number(k):
    return type(k) is int and k >= 0


def check_item(item, expected, diagnostic=False):
    products = item["products"]
    require(set(products) == {*SIDES, "count", "exp2"}, "wrong number of controls")
    row = products["control"]
    require(all(obj == row for obj in products.values()), "different compiler outputs")
    require(row["status"] == expected and all(sha(row[k]) for k in ("obj", "deps", "stderr")), "status")
    for data, count in (("obj", "size"), ("deps", "dep_bytes"), ("stderr", "diagnostic_bytes")):
        require(number(row[count]) and (row[count] == 0) == (row[data] == EMPTY), data)
    require((row["size"] > 0) == (expected == 0) and (expected or row["dep_bytes"] > 0)
            and (row["diagnostic_bytes"] > 0) == bool(diagnostic or expected), "output sizes")
    a, b, c, d = item["counters"]
    require(all(map(number, (a,b,c,d))) and b <= a and d <= c, "impossible recycle count")
    return a, b, c, d


def source_hashes():
    # Same real translation units as the previous include-search experiment.
    histories = json.loads(gzip.decompress((HERE.parent/"once/results/timing.json.gz").read_bytes()))
    require(histories["archive"] == prefixes.ARCHIVE_SHA, "previous archive")
    return {"macro-heavy": digest(SYNTH), **{k:histories["cases"][k]["source"] for k in NAMES[1:]}}


def measurements(doc, stages, rounds):
    require(doc["archive"] == prefixes.ARCHIVE_SHA and doc["stages"] == stages and doc["rounds"] == rounds
            and doc["harness"] == digest((HERE/"screen.py").read_bytes()) and doc["jobs"] == 1
            and doc["sources"] == source_hashes(), "input mismatch")
    names = [name+"-"+stage for stage in stages for name in NAMES if stage == "pp" or name != "macro-heavy"]
    require(set(doc["tests"]) == set(names), "missing timing group")
    for name in names:
        data = doc["tests"][name]
        require(len(data["times"]) == rounds, "incomplete timing")
        for i, trial in enumerate(data["times"]):
            require(set(trial) == {"order", *SIDES} and trial["order"] == ORDERS[i%4], "run order")
            require(all(number(trial[k]) and trial[k] > 0 for k in SIDES), "bad clock")
        show(name, data)
    required = set(NAMES)
    if "object" in stages:
        required.update(name+"-object" for name in NAMES[1:])
    require(set(doc["checks"]) == required, "missing reference outputs")
    for k, item in doc["checks"].items():
        counts = check_item(item, 0)
        require(all(counts), "unexercised buffer site")
        if not k.endswith("-object"):
            print(k, "argument / context calls and returns", *counts)


def stress(doc):
    require(doc["script"] == digest((HERE/"edges.py").read_bytes()) and set(doc["tests"]) == set(dict(cases())),
            "stress cases")
    for name, (status, data) in cases():
        item = doc["tests"][name]
        require(item["source"] == digest(data.encode()), "stress source")
        check_item(item, status, name == "warning")
    print(len(doc["tests"]), "stress cases have matching products and diagnostics")


def verify(source=None):
    info = json.loads((RESULTS/"identity.json").read_bytes())
    release = json.loads((HERE.parents[1]/"launch/results/identity.json").read_bytes())
    require(info["format"] == 1 and info["inputs"] == {k:digest((HERE/k).read_bytes()) for k in FILES}
            and info["input"] == generate.PIN and info["profile"] == release["profdata"]
            and sha(info["macro"]) and sha(info["cc1plus"]) and info["cc1plus"] != release["reference"],
            "engine identity")
    if source:
        require(info["macro"] == digest(generate.generate(source/"libcpp/macro.cc")), "different macro.cc")
    names = {"front", "object", "edges"}
    require(set(info["reports"]) == names == {p.name[:-8] for p in RESULTS.glob("*.json.gz")}, "report list")
    docs = {}
    for key in names:
        raw = gzip.decompress((RESULTS/(key+".json.gz")).read_bytes())
        require(digest(raw) == info["reports"][key]
                and not re.search(rb"/(?:work|tmp|home|Users)/", raw), "report "+key)
        doc = docs[key] = json.loads(raw)
        require(doc["format"] == 1 and doc["compiler"] == dict(target="x86_64-linux-gnu", cc1plus=info["cc1plus"])
                and doc["reference"] == dict(target="x86_64-linux-gnu", cc1plus=release["reference"]),
                "compiler mismatch")
    measurements(docs["front"], ["pp", "parse"], 12)
    measurements(docs["object"], ["object"], 4)
    for k in NAMES:
        require(docs["object"]["checks"][k]["counters"] == docs["front"]["checks"][k]["counters"],
                "inconsistent usage counts")
    stress(docs["edges"])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="regenerate the modified translation unit from GCC 16.2")
    verify(parser.parse_args().source)
