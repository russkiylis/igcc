#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check identity, visits, byte comparisons and the raw paired preprocessor timings."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
from statistics import median, quantiles

import generate
import edges
from screen import CASES, HERE, KEYS, digest, prefixes, require, show

RESULTS = HERE/"results"


def sha(s):
    return isinstance(s, str) and len(s) == 64 and set(s) <= set("0123456789abcdef")


def count(n):
    return type(n) is int and n >= 0


def output(row):
    require(all(sha(row[k]) for k in ("out", "deps", "stderr"))
            and count(row["size"]) and row["size"] > 0, "preprocessed output")


def visits(c):
    require(set(c) == set(KEYS) and all(count(n) for n in c.values()), "counter keys")
    require(c["checks"] <= c["indexed"] <= c["all"] and c["imports"] <= c["checks"]
            and c["late"] <= c["marks"], "visit accounting")


def timing(doc):
    require(doc["archive"] == prefixes.ARCHIVE_SHA and doc["script"] == digest((HERE/"screen.py").read_bytes())
            and doc["jobs"] == 1 and doc["pairs"] == 20 and set(doc["cases"]) == set(CASES), "screen")
    for name in CASES:
        v = doc["cases"][name]
        require(sha(v["source"]) and len(v["pairs"]) == doc["pairs"], name)
        output(v["control_outputs"])
        require(v["index_outputs"] == v["check_outputs"] == v["control_outputs"] == v["released_outputs"],
                "preprocessing mismatch")
        c = v["counts"]
        visits(c)
        if name in ("mixed", "dense"):
            require(c["checks"] == 4095 and c["marks"] == (1 if name == "mixed" else 4096), "synthetic")
        ratios = []
        for i, pair in enumerate(v["pairs"]):
            order = ["index", "control"] if i % 2 else ["control", "index"]
            require(pair["order"] == order and all(count(pair[k]) and pair[k] > 0 for k in order),
                    "pair order or time")
            ratios.append(pair["control"]/pair["index"])
        show(name, v)
        q = quantiles(ratios, n=4, method="inclusive")
        print(f"  {sum(v > 1 for v in ratios)} wins, paired median {median(ratios):.3f}, "
              f"middle half {q[0]:.3f}…{q[2]:.3f}")


def probes(doc):
    require(doc["script"] == digest((HERE/"edges.py").read_bytes()) and doc["cases"].keys() == edges.CASES.keys(),
            "edge cases")
    for k, src in edges.CASES.items():
        row = doc["cases"][k]
        require(row["source"] == digest(src.encode()), "boundary source")
        visits(row["counts"])
        output(row["validation"])
        match = row["released"]
        require(match == row["control"] == row["index"]
                and match == dict(row["validation"], compiled=match["compiled"])
                and all(sha(match["compiled"][field]) for field in ("obj", "deps", "stderr")), k)
    cases = doc["cases"]
    require(cases["late"]["counts"]["late"] > 0 and cases["late"]["counts"]["link_walks"] > 0
            and cases["import"]["counts"]["imports"] > 0, "missed a rare path")
    print(len(cases), "include tests")


def verify(source):
    engine = json.loads((RESULTS/"identity.json").read_bytes())
    require(engine["inputs"] == {k: digest((HERE/k).read_bytes()) for k in (
        "build", "generate.py", "links.inc", "measure.inc", "engine.mk")}, "sources")
    require(engine["input"] == generate.PIN and all(sha(engine[k]) for k in ("cc1plus", "files", "profile")),
            "binary identity")
    if source:
        generated = generate.generate(source/"libcpp/files.cc", True)
        require(engine["files"] == digest(generated.encode()), "generated file")
    ref, = (l.split()[0] for l in (HERE.parents[1]/"results/validation/amd64/build-info").read_text().splitlines()
            if l.endswith("  cc1plus"))
    require(ref != engine["cc1plus"], "wrong control")
    for k, check in (("timing", timing), ("edges", probes)):
        raw = gzip.decompress((RESULTS/(k+".json.gz")).read_bytes())
        require(digest(raw) == engine["reports"][k], "report "+k)
        doc = json.loads(raw)
        require(doc["format"] == 1 and doc["compiler"] == dict(target="x86_64-linux-gnu", cc1plus=engine["cc1plus"])
                and doc["reference"] == dict(target="x86_64-linux-gnu", cc1plus=ref), "compilers")
        check(doc)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path)
    verify(cli.parse_args().source)
