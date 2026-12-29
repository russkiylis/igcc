#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit two-edit timing, recorded source spans, partial outputs and retried work."""
import gzip
import json
from statistics import median

import trial
import compose
from compare import CHANGES
from verify_rebuild import BAD, HERE, digest, positive, raw, require, sha, successful, EMPTY
import verify_rebuild
import verify_retry

RESULTS=compose.HERE/"results"


def previous(name,pin):
    data=raw(HERE/"results",name)
    require(digest(data)==pin,"earlier record")
    return json.loads(data)


def total(t):
    parts=[t[k] for k in ("plan_ns","frontend_ns","join_ns","assembly_ns")]
    require(all(map(positive,parts)) and sum(parts)==t["ns"],"timing")


def regions(t,n,basis,names):
    require(t["first_skipped"]==t["through"]+1 and t["omitted"]==n-t["through"]>0,"skip point")
    shift=last=0
    for change,key in zip(t["changes"],names,strict=True):
        one=basis["rounds"][0][key]["trial"]["change"]
        require(0<one["index"]<=t["through"] and last<=one["prefix"],"edit order")
        expected={k:one[k] for k in ("symbol","index","old","new")}
        expected.update(start=one["prefix"],end=one["end_before"],size_old=one["old_bytes"],
                        size_new=one["new_bytes"],trial_start=one["prefix"]+shift,
                        trial_end=one["end_after"]+shift)
        require(change==expected,"unrecognized assembly or unadjusted offsets")
        shift+=one["new_bytes"]-one["old_bytes"]
        last=one["end_before"]


def verify(doc,full):
    original=previous("backend",verify_rebuild.SHA)
    retried=previous("retry",verify_retry.SHA)
    require(doc["format"]==doc["jobs"]==1 and doc["full"] is full and doc["pch"] is False and
            doc["archive"]==original["archive"] and doc["compiler"]==original["tool"] and
            doc["options"]==original["options"] and doc["scripts"]==trial.scripts() and
            doc["generated"]==digest(compose.source()) and doc["classic"]==retried["plugin"] and
            sha(doc["plugin"]) and doc["classic"]!=doc["plugin"],"trial inputs")
    base=doc["base"]["record"]
    n=base["functions"]
    require(all(base[k]==original["base"]["trial"][k] for k in ("saved_bytes","state_bytes","functions"))
            and n==30706 and base["through"]==0 and not base["lines"],"recording")
    spans=base["spans"]
    last=0
    for i,start,end in spans:
        require(last<i<=n and 1<=start<=end,"source map")
        last=i
    require(len(spans)==294,"main-file spans")
    signatures={}
    def group(row,order,mode,first):
        ref=(original["base"] if mode=="base" else retried["late"] if mode=="both" else
             original["fallback"][mode] if mode in BAD else original["rounds"][0][mode])
        require(row["source"]==ref["source"] and row["order"]==list(order)
                and set(row)=={"order","source",*order},"source or order")
        out=row["ordinary"]["output"]
        successful(out)
        require(out["stderr"]==EMPTY and out["deps"]==base["output"]["deps"]
                and out["obj"]==signatures.setdefault(mode,out["obj"]),"different output")
        for k in order:
            t=row[k]
            require(t["output"]==out and positive(t["ns"]),"control mismatch")
            if k=="ordinary":
                continue
            if k=="classic":
                early=ref["trial"]
                require(all(t[i]==early[i] for i in ("at","reason"))
                        and positive(t["refused_ns"]) and positive(t["retry_ns"])
                        and t["ns"]>=t["refused_ns"]+t["retry_ns"],"repeated compilation")
                continue
            total(t)
            require(sha(t["assembly"]) if first else "assembly" not in t,"assembly control")
            if k=="record":
                continue
            if k=="rollback":
                loop=original["rounds"][0]["loop"]["trial"]["change"]
                require(t["through"]==0 and not t["lines"] and t["reason"]=="rolled back"
                        and t["at"]==loop["index"]+1 and t["rejected"]==ref["trial"]["at"]
                        and t["prefix"]==loop["end_after"] and "changes" not in t
                        and t.get("assembly")==row["mapped"].get("assembly"),"rollback position")
                continue
            require(k=="mapped","unknown algorithm")
            names=("loop","value") if mode=="both" else (mode,)
            hits={str(line):[i for i,a,b in spans if a<=line<=b] for line in (CHANGES[v][0] for v in names)}
            require(all(hits.values()) and t["lines"]==hits and t["through"]==max(map(max,hits.values())),
                    "prediction")
            if mode in BAD:
                require(all(t[k]==ref["trial"][k] for k in ("at","reason")) and
                        "changes" not in t and "omitted" not in t,"unrecognized fallback")
            else:
                require("reason" not in t,"unexpected refusal")
                regions(t,n,original,names)
    group(doc["base"],("ordinary","record"),"base",True)
    rounds=doc["rounds"]
    require(len(rounds)==(4 if full else 1),"round count")
    for i,r in enumerate(rounds):
        group(r,trial.order(i),"both",i==0)
    singles=set(CHANGES) if full else {"loop"}
    require(set(doc["after"])==singles,"missing recovery checks")
    for key,row in doc["after"].items():
        group(row,("mapped","ordinary"),key,True)
    require(len(set(signatures.values()))==2+len(singles),"inputs produced identical objects")
    print("full" if full else "pilot",n,"functions",len(spans),"spans",base["saved_bytes"]+base["state_bytes"],"bytes")
    for side in trial.SIDES:
        sec=median(r[side]["ns"] for r in rounds)/1e9
        change=median(r[side]["ns"]/r["ordinary"]["ns"]-1 for r in rounds)
        print(side,round(sec,4),f"{change:+.2%}",sum(r[side]["ns"]<r["ordinary"]["ns"] for r in rounds))
    return spans


def read(kind):
    pins=json.loads((RESULTS/"identity.json").read_text())
    require(set(pins)=={"pilot","full"} and kind in pins,"trial set")
    body=raw(RESULTS,kind)
    require(digest(body)==pins[kind],"record")
    return json.loads(body)


if __name__=="__main__":
    a=verify(read("pilot"),False)
    b=verify(read("full"),True)
    require(a==b,"source map changed")
