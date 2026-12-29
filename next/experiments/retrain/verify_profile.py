#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit both compiler hashes, profile identities, coverage and paired tests."""
import json

from time_profile import HERE,SETS,digest,require
import time_profile as runner
import verify_terminal as v
from verify_terminal import read,sha,released

RESULTS=HERE/"results"


def layout(d):
    require(set(d)==set(runner.SIDES),"profile labels")
    for key,q in d.items():
        require(set(q)=={"profiled","skipped","stale","stale_samples"}
                and all(type(x) is int and x>=0 for x in q.values())
                and q["profiled"]>q["skipped"] and q["stale"]<q["profiled"],"function counts")
        if not q["stale"]:
            require(not q["stale_samples"],"missing stale functions")
    require(d["leaves"]["stale"]==13 and d["leaves"]["stale_samples"]==5566028
            and d["previous"]["stale"]==0,"historical profile mismatch")


def verify():
    doc=json.loads((RESULTS/"identity.json").read_bytes())
    old=json.loads((v.RESULTS/"identity.json").read_bytes())
    inputs=doc["inputs"]
    cc=doc["compiler"]
    same=doc["repeated"]
    require(doc["format"]==1 and type(same) is bool and doc["profile"]==old["profile"] and
            set(inputs)=={"original","trial","unit","fdata","control","matched"} and
            all(inputs[k]==old["inputs"][k] for k in ("original","trial","unit","fdata")) and
            all(map(sha,inputs.values())) and inputs["matched"] not in (inputs["fdata"],inputs["control"]),
            "training or sources")
    require(set(cc)==set(runner.SIDES) and len(set(cc.values()))==4 and all(map(sha,cc.values())) and
            cc["leaves"]==old["compiler"]["leaves"] and
            (cc["control"]==old["compiler"]["previous"]) is same and
            cc["previous"]==old["compiler"]["exp2" if same else "previous"],"binary mapping")
    layout(doc["layout"])
    require(set(doc["reports"])=={p.name[:-8] for p in RESULTS.glob("*.json.gz")}==set(SETS),"measurements")
    original=released("separate")
    totals={}
    for k in SETS:
        data=read(RESULTS,k,doc)
        require(data["repeated"] is same and data["transferred"]==old["compiler"]["previous"]
                and data["layout"]==doc["layout"],"layout provenance")
        totals[k]=v.trial(data,doc,k,original,runner)
    print("first position","exp2" if same else "old profile")
    runner.compare("original flags",totals["screen"]+totals["holdout"])


if __name__=="__main__":
    verify()
