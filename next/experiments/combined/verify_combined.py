#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the recorded 2 by 2 trial and the direct references for all six source states."""
import gzip
import json
import re
from statistics import median

from run_combined import HERE,SIDES,combined,digest,order,require,scripts
import verify_checkpoint as ck
from verify_checkpoint import EMPTY,positive,sha,successful

RESULTS=HERE/"results"
DEBUG=HERE.parents[1]/"debug/results/identity.json"


def validate(doc,ref,full):
    base=doc["base"]
    release=json.loads(DEBUG.read_bytes())
    require(doc["format"]==1 and doc["pch"] is False and doc["full"] is full and
            doc["gcc"]==ref["compiler"] and doc["lab"]==dict(doc["gcc"],cc1plus=release["cc1plus"]) and
            doc["options"]==ref["options"] and doc["archive"]==ref["archive"] and doc["scripts"]==scripts()
            and sha(doc["plugin"]) and doc["plugin"]!=doc["rear"]==ref["plugin"] and
            doc["generated"]==digest(combined.source()) and positive(doc["cut"]) and sha(doc["prefix"]),
            "inputs and compiler versions")
    parents=doc["parents"]
    require(set(parents)=={"front","both"} and
            all(all(positive(v[k]) for k in ("setup_ns","tokens","rss_kib")) for v in parents.values())
            and parents["front"]["tokens"]==parents["both"]["tokens"],"different parser setup")
    outputs={}
    def check(row,seq,original,first=True):
        require(row["source"]==original["source"] and row["order"]==list(seq) and sha(row["assembly"]) and
                ("direct" in row)==first and (not first or row["assembly"]==row["direct"]),"source or order")
        key=row["source"]
        out=row["exp2"]["output"]
        successful(out)
        require(out["stderr"]==EMPTY and out["deps"]==base["exp2"]["output"]["deps"] and
                outputs.setdefault(key,(out["obj"],row["assembly"]))==(out["obj"],row["assembly"]),
                "outputs are not stable")
        control=original["record" if row is base else "mapped"]
        for side in SIDES:
            d=row[side]
            require(positive(d["ns"]) and d["output"]==out,"unexpected output or clock")
            if side=="front":
                require(positive(d["frontend_ns"]) and positive(d["assemble_ns"]) and
                        d["ns"]==d["frontend_ns"]+d["assemble_ns"],"front controls")
            if side not in ("both","rear"):
                continue
            ck.total(d)
            if row is base:
                fields=("functions","spans","saved_bytes","state_bytes","through","lines")
            elif "reason" in control:
                fields=("through","lines","at","reason")
                require("changes" not in d and "omitted" not in d,"did not fall back")
            else:
                fields=("through","lines","first_skipped","omitted","changes")
                require("reason" not in d,"unexpected fallback")
            require(all(d[k]==control[k] for k in fields),"different backend decisions")
    check(base,SIDES,ref["base"])
    require(len(doc["rounds"])==(4 if full else 1),"round count")
    for i,row in enumerate(doc["rounds"]):
        check(row,order(i),ref["rounds"][i],i==0)
    names=("loop","value","branch","string") if full else ()
    require(set(doc["after"])==set(names),"missing recovery edits")
    for i,tag in enumerate(names):
        check(doc["after"][tag],order(i),ref["after"][tag])
    require(len(outputs)==len({v[0] for v in outputs.values()})==2+len(names),"undetected edit")
    print("full" if full else "pilot",doc["cut"],"bytes",parents["front"]["tokens"],"tokens")
    for name in SIDES:
        setup=parents[name]["setup_ns"] if name in parents else 0
        pair=[r[name]["ns"]/1e9 for r in doc["rounds"]]
        print(name,f"setup+original {(setup+base[name]['ns'])/1e9:.4f} s, edits {median(pair):.4f} s")


def verify():
    pins=json.loads((RESULTS/"identity.json").read_bytes())
    require(set(pins)=={f.name[:-8] for f in RESULTS.glob("*.json.gz")}=={"pilot","full"},"measurements")
    seen=[]
    for k in ("pilot","full"):
        raw=gzip.decompress((RESULTS/(k+".json.gz")).read_bytes())
        require(digest(raw)==pins[k] and
                not re.search(rb"/(work|tmp|Users|home|Volumes)/|ssh-ed25519|192\.168\.",raw),"report")
        doc=json.loads(raw)
        validate(doc,ck.read("full"),k=="full")
        seen.append((doc["plugin"],doc["prefix"],doc["cut"]))
    require(seen[0]==seen[1],"different compiler extension or input")


if __name__=="__main__":
    verify()
