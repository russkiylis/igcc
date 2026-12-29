#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify regular, non-resumed compiles against the separate pre-BOLT trial."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from statistics import median
import sys

import measure
from measure import HERE,SETS,SIDES,digest,prefixes,require,scripts,tasks,compare
from verify_plain import machine,read,sha
from visit import generate
sys.path.insert(0,str(HERE.parent))
from verify_trials import clocks,released

RESULTS=HERE/"results"
GNU="23ee99bd47606689a0737c70b8a590d880ac1ce1cdb1af6da93821515998b331"


def verify_products(products,runner=measure):
    ref=products["direct"]
    require(set(ref)=={"obj","status","deps","stderr"} and type(ref["status"]) is int
            and ref["status"]==0 and ref["stderr"]==digest(b"") and sha(ref["deps"])
            and sha(ref["obj"]) and products=={k:ref for k in ("direct",*runner.SIDES)},"outputs")


def verify_times(rows,n,runner=measure):
    clocks(rows,runner,n)
    counts=Counter(pair for r in rows for pair in zip(r["order"],r["order"][1:]))
    require(len(counts)==12 and set(counts.values())=={n//4},"unbalanced predecessor")


def trial(doc,meta,kind,control,runner=measure):
    rounds=4 if kind=="optimized" else 8
    require(doc["format"]==1 and doc["kind"]==kind and doc["jobs"]==1 and doc["rounds"]==rounds
            and doc["qt"]==tasks.PIN and doc["archive"]==prefixes.ARCHIVE_SHA and doc["scripts"]==runner.scripts()
            and doc["inputs"]==meta["inputs"] and set(doc["cases"])==set(SETS[kind])
            and doc["compiler"]=={k:machine(meta["compiler"][k]) for k in runner.SIDES},"inputs")
    rows=[]
    for key in SETS[kind]:
        item=doc["cases"][key]
        ref=control["cases"][key]
        require((item["input"],item["flags"])==(ref["input"],ref["flags"])
                and item["extra"]==(["-O2"] if kind=="optimized" else []),"original flags")
        verify_times(item["times"],rounds,runner)
        verify_products(item["products"],runner)
        elapsed=[median(t[k]["wall"] for t in item["times"]) for k in runner.SIDES]
        print(key,*(f"{v/1e9:.4f}" for v in elapsed),f"{elapsed[0]/elapsed[-1]:.3f}x")
        rows+=item["times"]
    runner.compare(kind,rows)
    return rows


def verify(source=None):
    meta=json.loads((RESULTS/"identity.json").read_text())
    base=json.loads((HERE.parent/"plain/results/identity.json").read_text())
    seen=json.loads((HERE.parent/"seen/results/identity.json").read_text())
    require(meta["format"]==1 and meta["profile"]==base["profile"]==seen["profile"]
            and meta["inputs"]==dict(gnu=GNU,original=seen["native"],trial=seen["leaves"]["compiler"],
                                      unit=seen["leaves"]["unit"],fdata=base["old"])
            and sha(meta["inputs"]["trial"]) and seen["native"]==base["inputs"]["original/cc1plus"],
            "profiles or compiler sources")
    ids=meta["compiler"]
    require(set(ids)==set(SIDES) and len(set(ids.values()))==4 and ids["gnu"]==GNU
            and all(ids[k]==base["compiler"][k] for k in ("exp2","previous")),"compiler controls")
    require(set(meta["reports"])==set(SETS)=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"reports")
    if source:
        require(digest(generate(source,"leaves"))==meta["inputs"]["unit"],"translation unit")
    control=released("separate")
    all_rows={}
    for key in SETS:
        all_rows[key]=trial(read(RESULTS,key,meta),meta,key,control)
    compare("original flags",all_rows["screen"]+all_rows["holdout"])


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path)
    verify(p.parse_args().source)
