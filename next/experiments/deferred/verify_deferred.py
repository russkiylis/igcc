#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the pinned source transformation, compiler identities, paired timings and late C++ decisions."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import re

from make_unit import FIELDS, MODES, PIN, generate
from measure import EXTRA, HEAVY, HERE, ORDER, digest, display, prefixes, require

RESULTS = HERE/"results"
INPUTS = ("build", "make_unit.py", "../specializations/trial.mk")


def sha(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value))


def source_ids():
    old = json.loads(gzip.decompress((HERE.parent/"once/results/timing.json.gz").read_bytes()))
    rows = {k:old["cases"][k]["source"] for k in ("settings.cpp", "messagemanager.cpp", "lexer")}
    return {"vtables":digest(HEAVY), **rows, **{k:digest(data) for k,(data,_) in EXTRA.items()}}


def counters(item):
    require(set(item) == set(FIELDS) and all(type(v) is int and v >= 0 for v in item.values()), "counts")
    passes, visits, saved, primary, secondary, overlap, yes, disagree, expands = (item[k] for k in FIELDS)
    require(passes >= 1 and visits >= saved >= max(primary, secondary) and min(primary, secondary) >= overlap >= yes,
            "counter bounds")
    require(overlap >= primary+secondary-saved and secondary >= expands and disagree == 0,
            "inconsistent decisions")
    return overlap


def compare(row, source, key):
    require(row["source"] == source and sha(row["options"]), "input file or options")
    observed = counters(row["counters"])
    outputs = row["products"]
    require(set(outputs) == {"exp2", *MODES} and all(v == outputs["control"] for v in outputs.values()),
            "different products")
    product = outputs["control"]
    require(product["size"] > 0 and product["status"] == 0 and all(sha(product[k]) for k in ("obj", "deps", "stderr"))
            and product["diagnostics"] >= 0 and (product["diagnostics"] == 0) == (product["stderr"] == digest(b"")),
            "bad compile")
    if key == "unused":
        require(product["diagnostics"] > 0, "missing inline warning")
    return observed


def verify(data, identity, source=None):
    release = json.loads((HERE.parents[1]/"launch/results/identity.json").read_text())
    require(identity["format"] == 1 and identity["inputs"] == {k:digest((HERE/k).read_bytes()) for k in INPUTS}
            and identity["profile"] == release["profdata"] and identity["units"]["control"] == PIN,
            "source inputs")
    if source:
        blob = (source/"gcc/cp/decl2.cc").read_bytes()
        require({m:digest(generate(blob, m)) for m in MODES} == identity["units"], "source modifications")
    require(data["harness"] == digest((HERE/"measure.py").read_bytes()) and data["format"] == data["jobs"] == 1
            and data["source"] == prefixes.ARCHIVE_SHA and data["units"] == identity["units"]
            and set(data["units"]) == set(MODES) and len(set(data["units"].values())) == 3
            and all(map(sha, data["units"].values())), "workload")
    engines = {**identity["cc1plus"], "exp2":release["reference"]}
    require(len(set(engines.values())) == 4 and all(map(sha, engines.values()))
            and set(engines) == {*MODES, "exp2"}
            and data["compiler"] == {k:dict(target="x86_64-linux-gnu", cc1plus=v) for k,v in engines.items()},
            "compiler mismatch")
    specs = {"vtables":(False, 8), "lexer":(False, 8), "messagemanager.cpp":(True, 4)}
    require(set(data["timing"]) == set(specs), "test coverage")
    for key, (syntax, pairs) in specs.items():
        test = data["timing"][key]
        rows = test["rows"]
        require(test["syntax"] is syntax and len(rows) == pairs, "wrong stage or pair count")
        for i, item in enumerate(rows):
            require(set(item) == {"order", "control", "reuse"} and tuple(item["order"]) == ORDER[i%4]
                    and all(type(item[k]) is int and item[k] > 0 for k in ORDER[0]), "bad pair")
        display(key, rows)
    expected = source_ids()
    require(set(expected) == set(data["checks"]), "missing case")
    for key, source_id in expected.items():
        item = data["checks"][key]
        n = compare(item, source_id, key)
        print(key, item["counters"]["passes"], "passes,", n, "duplicate decisions")
    require(data["checks"]["vtables"]["counters"]["overlap"] > 0, "no coverage")


def read():
    identity = json.loads((RESULTS/"identity.json").read_text())
    raw = gzip.decompress((RESULTS/"timing.json.gz").read_bytes())
    require(digest(raw) == identity["report"] and not re.search(rb"/(?:work|tmp|home|Users)/", raw),
            "measurement file")
    return json.loads(raw), identity


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, help="also check the three files against the patched exp2 compiler source")
    verify(*read(), source=cli.parse_args().source)
