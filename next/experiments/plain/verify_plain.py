#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify that only the compiler binary was selected and the workload matches the layout trials."""
from collections import Counter
import gzip
import json
import re

from time_plain import (HERE, SCREEN, HOLDOUT, SIDES, digest, order, prefixes, require, scripts,
                        show, stats, tasks)

LAYOUT=HERE.parent/"layout/results"
RESULTS=HERE/"results"


def sha(value):
    return isinstance(value,str) and re.fullmatch("[a-f0-9]{64}",value)


def machine(h):
    require(sha(h),"compiler hash")
    return dict(cc1plus=h,target="x86_64-linux-gnu")


def read(folder,name,info):
    raw=gzip.decompress((folder/(name+".json.gz")).read_bytes())
    require(digest(raw)==info["reports"][name] and
            not re.search(rb"/(?:work|home|tmp|Users|Volumes)/|192\.168\.|ssh-ed25519",raw),"report")
    return json.loads(raw)


def clocks(times,n):
    require(len(times)==n and n in (4,8,12),"round count")
    transitions=Counter()
    for i,row in enumerate(times):
        labels=row["order"]
        require(labels==order(i) and set(row)=={"order",*SIDES},"round order")
        transitions.update(zip(labels,labels[1:]))
        for k in SIDES:
            require(set(row[k])=={"wall","cpu"} and all(type(v) is int and v>0 for v in row[k].values()),
                    "clock")
    require(len(transitions)==12 and set(transitions.values())=={n//4},"unbalanced predecessors")


def products(data):
    ref=data["direct"]
    require(set(ref)=={"obj","deps","status","stderr"} and type(ref["status"]) is int and
            ref["status"]==0 and ref["stderr"]==digest(b"") and sha(ref["deps"]) and sha(ref["obj"]) and
            data=={k:ref for k in ("direct",*SIDES)},"outputs differ")


def verify_trial(doc,key,n,meta,control):
    require(doc["format"]==1 and doc["kind"]==key and doc["jobs"]==1 and doc["archive"]==prefixes.ARCHIVE_SHA
            and doc["qt"]==tasks.PIN and doc["scripts"]==scripts() and doc["rounds"]==n,"benchmark design")
    require(doc["inputs"]==meta["inputs"] and doc["compiler"]=={k:machine(meta["compiler"][k]) for k in SIDES},
            "tools or training")
    names=SCREEN if key=="screen" else HOLDOUT
    require(set(doc["cases"])==set(names),"workload")
    all_rows=[]
    for name in names:
        case=doc["cases"][name]
        require(all(case[k]==control["cases"][name][k] for k in ("input","flags")),"changed input")
        products(case["products"])
        clocks(case["times"],n)
        show(name,case["times"])
        all_rows.extend(case["times"])
    for old,new in (("exp2","previous"),("exp2","current"),("previous","current"),("exp2","lab3")):
        wall,wins=stats(all_rows,old,new)
        cpu,_=stats(all_rows,old,new,"cpu")
        print(f"{key} {new}/{old}: elapsed {wall:+.2%}, CPU {cpu:+.2%}, {wins}/{len(all_rows)} faster")


def verify():
    meta=json.loads((RESULTS/"identity.json").read_text())
    base=json.loads((LAYOUT/"identity.json").read_text())
    proof=read(LAYOUT,"lab2",base)
    require(meta["format"]==1 and meta["old"]==base["old_profile"] and meta["profile"]==base["profdata"]
            and set(meta["inputs"])=={"original/cc1plus","fresh/cpp.fdata"}
            and all(map(sha,meta["inputs"].values()))
            and meta["inputs"]["fresh/cpp.fdata"]!=meta["old"]
            and meta["compiler"]["lab3"]==base["cc1plus"]
            and machine(meta["compiler"]["exp2"])==proof["compiler"]["exp2"]
            and set(meta["compiler"])==set(SIDES) and len(set(meta["compiler"].values()))==4,"provenance")
    groups={"screen":4,"holdout":8}
    require(set(meta["reports"])==set(groups)=={f.name[:-8] for f in RESULTS.glob("*.json.gz")} and
            not set(SCREEN).intersection(HOLDOUT),"different case selection")
    for k,n in groups.items():
        verify_trial(read(RESULTS,k,meta),k,n,meta,proof)


if __name__=="__main__":
    verify()
