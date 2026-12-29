#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate archived measurements against the independent whole-GIMPLE experiment."""
import gzip
import json
from statistics import median

import time_splice as trial
from time_splice import HERE,digest,require
import verify_checkpoint as ck
from verify_checkpoint import sha,positive,EMPTY,raw

RESULTS=HERE/"results"


def product(a):
    require(set(a)=={"status","stderr","obj","deps"} and a["status"]==0 and type(a["status"]) is int
            and sha(a["obj"]) and sha(a["deps"]) and a["stderr"]==EMPTY,"output")


def validate(d,ref,full):
    require(d["format"]==1 and d["full"] is full and d["jobs"]==1 and d["pch"] is False
            and d["compiler"]==ref["compiler"] and d["archive"]==ref["archive"] and
            d["options"]==ref["options"] and d["scripts"]==trial.scripts() and
            sha(d["plugin"]) and positive(d["close_ns"]),"compiler or runner")
    base=d["base"]["retain"]
    orig=ref["base"]["record"]
    require(base["functions"]==orig["functions"]==30706 and base["bytes"]==orig["saved_bytes"]
            and base["locations"]>=base["bodies"]>=2 and 0<=base["preamble"]<base["bytes"]
            and positive(base["parent_rss_kib"]) and positive(base["setup_ns"]) and
            sum(base[k] for k in ("setup_ns","worker_ns","assembly_ns"))<=base["ns"],"snapshot")
    seen={}

    def group(g,other,sequence,kind,first):
        require(g["order"]==list(sequence) and g["source"]==other["source"] and positive(g["ordinary"]["ns"]),
                "order, input or timing")
        key="retain" if kind=="base" else "splice"
        fast=g[key]
        out=g["ordinary"]["output"]
        product(out)
        require(fast["output"]==out and out["deps"]==base["output"]["deps"] and
                out["obj"]==seen.setdefault(kind,out["obj"]),"comparison")
        require(all(positive(fast[k]) for k in ("rss_kib","faults","ns","worker_ns","assembly_ns")) and
                (sha(fast["assembly"]) if first else "assembly" not in fast),"checks")
        if kind=="base":
            return
        parts=("parse_ns","plan_ns","worker_ns","join_ns","assembly_ns")
        require(all(positive(fast[k]) for k in parts) and
                0<=fast["ns"]-sum(fast[k] for k in parts)<10000000,"component time")
        changes=other["mapped"]["changes"]
        require(fast["changes"]==changes and fast["through"]==changes[-1]["index"] and
                fast["lines"]==[{713:403,776:512}[e["index"]] for e in changes],"function bytes or ranges")

    group(d["base"],ref["base"],("retain","ordinary"),"base",True)
    require(len(d["rounds"])==(4 if full else 1) and set(d["single"])==({"loop","value"} if full else set()),
            "test set")
    for i,r in enumerate(d["rounds"]):
        order=("splice","ordinary") if i in (0,3) else ("ordinary","splice")
        group(r,ref["rounds"][0],order,"both",i==0)
    for name,row in d["single"].items():
        group(row,ref["after"][name],("splice","ordinary"),name,True)
    require(len(set(seen.values()))==len(seen),"ignoring changes")
    print("full" if full else "pilot","snapshot MiB",round(base["parent_rss_kib"]/1024,1),
          "first ordinary and retain",*(round(d["base"][k]["ns"]/1e9,4) for k in ("ordinary","retain")))
    for k in ("ordinary","splice"):
        print(k,round(median(r[k]["ns"] for r in d["rounds"])/1e9,4))
    print("speedup",round(median(r["ordinary"]["ns"]/r["splice"]["ns"] for r in d["rounds"]),3))
    print("phase ms",*(round(median(r["splice"][k] for r in d["rounds"])/1e6,2)
                      for k in ("plan_ns","parse_ns","worker_ns","join_ns","assembly_ns")))


def read(kind):
    pins=json.loads((RESULTS/"identity.json").read_bytes())
    require(set(pins)=={"pilot","full"}=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"reports")
    data=raw(RESULTS,kind)
    require(digest(data)==pins[kind],"trial digest")
    return json.loads(data)


if __name__=="__main__":
    ref=ck.read("full")
    pilot=read("pilot")
    extended=read("full")
    require(pilot["plugin"]==extended["plugin"],"different plugin")
    validate(pilot,ref,False)
    validate(extended,ref,True)
