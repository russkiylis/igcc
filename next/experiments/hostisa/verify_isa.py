#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep host tuning, BOLT and requested target separate in the archived experiment."""
import json

import time_isa as bench
from time_isa import HERE,SETS,SIDES,digest,require
import target
import verify_terminal as v
from verify_plain import machine,read,sha

RESULTS=HERE/"results"


def check_target(d,meta):
    require(d["format"]==1 and d["helpers"]==bench.scripts() and
            d["script"]==digest((HERE/"target.py").read_bytes()) and
            d["program"]==digest(target.TEXT) and
            d["compiler"]=={k:machine(meta["compiler"][k]) for k in SIDES},"target test inputs")
    ref=d["results"]["generic"]
    require(d["results"]=={k:ref for k in SIDES} and set(ref)==set(target.TARGETS),"target equivalence")
    for k,flags in target.TARGETS.items():
        q=ref[k]
        require(q["status"]==0 and q["flags"]==flags and set(q["macros"])==set(target.DIALECTS) and
                len(q["macros"])==28 and all(map(sha,q["macros"].values())) and
                set(q["products"])=={"sample.o","sample.d","probe"} and
                all(map(sha,q["products"].values())),"target coverage")
        require(len(set(q["macros"].values()))>=14,"language modes")
    require(ref["v3"]["macros"]!=ref["base"]["macros"] and
            ref["without-avx"]["macros"]!=ref["v3"]["macros"] and
            ref["v3"]["products"]["sample.o"]!=ref["base"]["products"]["sample.o"],"no target sensitivity")


def check_layout(q):
    require(set(q)=={"generic_bolt","wide_bolt"} and q["generic_bolt"]["stale"]==0,"BOLT controls")
    for k,r in q.items():
        require(set(r)=={"profiled","skipped","stale","stale_samples"} and
                all(type(v) is int and v>=0 for v in r.values()) and r["profiled"]>r["skipped"] and
                (r["stale"]>0 or not r["stale_samples"]),"BOLT coverage")
        print(k,"profiled",r["profiled"],"stale",r["stale"],"stale samples",r["stale_samples"])


def verify():
    meta=json.loads((RESULTS/"identity.json").read_bytes())
    plain=json.loads((HERE.parent/"plain/results/identity.json").read_bytes())
    base=json.loads((HERE.parent/"reproduce/results/comparison.json").read_bytes())["results"]["release"]
    ids=meta["compiler"]
    ins=meta["inputs"]
    require(meta["format"]==1 and set(ids)==set(SIDES) and len(set(ids.values()))==4 and
            all(map(sha,ids.values())) and ids["generic"]==plain["inputs"]["original/cc1plus"]==base["stages"]["native"]
            and ids["generic_bolt"]==plain["compiler"]["previous"],"compiler identities")
    require(set(ins)=={"flags","tuned","recipe","fdata","profdata"} and all(map(sha,ins.values()))
            and ins["flags"]==base["options"] and ins["tuned"]!=ins["flags"]
            and ins["recipe"]==digest(bench.widened((HERE/"../../tools/tune").read_bytes()))
            and ins["fdata"]==plain["old"] and ins["profdata"]==plain["profile"],"host inputs")
    check_layout(meta["layout"])
    require(set(meta["reports"])=={*SETS,"target"}=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"trials")
    rows={}
    control=v.released("separate")
    for k in SETS:
        d=read(RESULTS,k,meta)
        require(d["layout"]==meta["layout"],"changed BOLT profiles")
        rows[k]=v.trial(d,meta,k,control,bench)
    bench.compare("original flags",rows["screen"]+rows["holdout"])
    check_target(read(RESULTS,"target",meta),meta)
    print("Four compilers, each with 112 macro listings and four matching executed programs")


if __name__=="__main__":
    verify()
