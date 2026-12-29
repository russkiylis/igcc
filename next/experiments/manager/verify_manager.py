#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import re

import manager
from timing import COST, HEAVY, SIDES, ORDERS, COUNTERS, HERE, digest, prefixes, tasks, require, show
from edge_manager import FILES, cases

RESULTS = HERE/"results"
BUILD = ("manager.mk","build","manager.py","policy.inc")
OLD_INPUTS = "2b7fd812db8735b409b42682bc519ddb3e4f95a28c5c92064ab13a194bcaf9e0"  # 43c1b44
FINGERPRINT = "898a36d4b0584384d1d3a198ae8feccb81403cc117636642fb7792eb24cc8544"
EMPTY = digest(b"")


def sha(text):
    return isinstance(text,str) and re.fullmatch("[a-f0-9]{64}",text)


def nonnegative(value):
    return type(value) is int and value >= 0


def outputs(rows, invalid=False):
    require(set(rows) == {*SIDES,"count","exp2"} and all(v==rows["normal"] for v in rows.values()),
            "different output")
    sample = rows["normal"]
    require(sample["status"] == int(invalid) and sha(sample["stderr"])
            and (sha(sample["deps"]) or (invalid and sample["deps"] is None))
            and ((sample["obj"] is None and sample["stderr"]!=EMPTY) if invalid else sha(sample["obj"])),
            "unexpected compiler result")
    return sample["stderr"]


def checked_counts(item):
    require(set(item) == set(COUNTERS) and all(map(nonnegative,item.values())) and
            item["work"] >= item["empty"] and item["passes"] >= item["local"]+item["whole"],
            "impossible counts")


def measurements(d, unit, names, rounds, workload):
    require(d["archive"] == prefixes.ARCHIVE_SHA and d["tasks"] == tasks.PIN and d["unit"] == unit
            and d["workload"] == workload and d["harness"] == digest((HERE/"timing.py").read_bytes())
            and d["runs"] == rounds and d["jobs"] == 1 and set(d["cases"]) == set(names), "harness")
    for k in names:
        item = d["cases"][k]
        require(sha(item["source"]) and sha(item["options"]) and outputs(item["products"]) == EMPTY,
                "input or diagnostic")
        checked_counts(item["counters"])
        require(min(item["counters"].values()) > 0, "inactive variant")
        rows = item["times"]
        require(len(rows)==rounds and all(set(r)=={"order", *SIDES} and r["order"]==ORDERS[i%4]
                 and all(nonnegative(r[s]) and r[s] > 0 for s in SIDES) for i,r in enumerate(rows)),
                "clock or run order")
        show(k,rows)
        print(k, *(item["counters"][x] for x in COUNTERS))


def edge_tests(doc):
    require(doc["script"] == digest((HERE/"edge_manager.py").read_bytes())
            and set(doc["tests"]) == {k for k,_,_ in cases()}, "edge coverage")
    for k,code,flags in cases():
        test = doc["tests"][k]
        require(test["source"] == digest(code) and test["options"] == flags, "edge source")
        stderr = outputs(test["outputs"], k=="invalid")
        if k in ("dead","disabled","invalid"):
            require(stderr!=EMPTY, "missing diagnostic")
        checked_counts(test["counters"])
        dumps = test["reports"]
        first = dumps["normal"]
        require(set(dumps)=={*SIDES,"count","exp2"} and all(d==first for d in dumps.values())
                and set(first)==set(FILES.get(k,())) and all(sha(h) and h!=EMPTY for h in first.values()),
                "secondary output mismatch")
    require(doc["tests"]["verify"]["counters"]["empty"]==0 and
            doc["tests"]["off"]["counters"]["empty"]>0, "checking is not respected")
    print(len(doc["tests"]),"flag and diagnostics cases")


def read(key, info):
    raw = gzip.decompress((RESULTS/(key+".json.gz")).read_bytes())
    require(info["reports"][key] == digest(raw) and not re.search(rb"/(?:work|tmp|home|Users)/",raw),
            "report integrity")
    doc = json.loads(raw)
    ref = json.loads((HERE.parents[1]/"launch/results/identity.json").read_text())
    require(doc["format"] == 1 and doc["compiler"] == dict(cc1plus=FINGERPRINT,target="x86_64-linux-gnu")
            and doc["reference" if key!="edges" else "release"] ==
            dict(cc1plus=ref["reference"],target="x86_64-linux-gnu") and info["profile"]==ref["profdata"],
            "wrong compiler")
    return doc


def verify(source=None):
    info = json.loads((RESULTS/"identity.json").read_text())
    require(info["build"]=={k:digest((HERE/k).read_bytes()) for k in BUILD}
            and info["compiler"] == FINGERPRINT and manager.PIN==info["source"] and sha(info["passes"])
            and set(info["reports"])=={p.name[:-8] for p in RESULTS.glob("*.json.gz")}, "build identity")
    if source:
        require(digest(manager.generate((source/"gcc/passes.cc").read_bytes())) == info["passes"],"source patch")
    measurements(read("basic",info),info["passes"],COST,8,OLD_INPUTS)
    measurements(read("heavy",info),info["passes"],HEAVY,4,digest((HERE.parent/"pass_cost/observe.py").read_bytes()))
    edge_tests(read("edges",info))


if __name__=="__main__":
    cli=ArgumentParser(description="Verify the pass manager experiment")
    cli.add_argument("--source",type=Path)
    verify(cli.parse_args().source)
