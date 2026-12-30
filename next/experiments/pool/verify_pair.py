#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check grouping, simultaneous compilation, dependencies and all three archives."""
from collections import Counter
import gzip
import json
from statistics import median

import time_pair as trial
from time_pair import HERE, FILES, ORDERS, VARIANTS, b, digest, edits, pool, require
from verify_pool import LAB, CLIENT, audit, compiler, pos, sha
from pairs import timing

RESULTS = HERE/"two/results"


def settings(d,mode):
    ref = json.loads(gzip.decompress((HERE.parent/"qtguards/results/balanced.json.gz").read_bytes()))
    expected = dict(ref["qt"])
    expected.pop("jobs")
    require(d["format"]==1 and d["mode"]==mode and d["jobs"]==2 and d["client"]==CLIENT
            and d["reference"]==compiler(audit.REF) and d["editor"]==compiler(LAB["cc1plus"])
            and d["runtime"]=={k:LAB["runtime"][k] for k in ("editor.py","session.py","gate.py",
                                                              "planner.py","guarded")}
            and d["scripts"]==trial.scripts(),"changed inputs")
    require(d["qt"]==expected and d["changes"]==[ref["changes"][0],ref["changes"][2]]
            and sha(d["options"]),"Qt, moc or edit selection")
    require(len(d["products"])==3 and [r["side"] for r in d["runs"]]==[s for o in ORDERS[mode] for s in o],
            "order")
    for i,p in enumerate(d["products"]):
        require(set(p)=={*FILES,*(f+".d" for f in FILES),b.ARCHIVE} and all(map(sha,p.values())),
                "invalid product")
        if i:
            require({k for k in p if p[k]!=d["products"][i-1][k]}=={b.ARCHIVE,FILES[i-1]},"wrong edit")


def step(e, product, initial, grouped, checked):
    n = 2 if initial else 1
    shared = n if grouped or not initial else 0
    events = e["events"]
    require(e["groups"]==(1 if grouped else 2) and e["candidates"]==2 and e["launched"]==n
            and 0<e["plan_ns"]<=e["ns"] and e["status"]==0 and e["reused_plan"] is not initial
            and e["served"]==shared and e["direct"]==n-shared and e["verified"]==shared*checked
            and len(events)==n and len({t["id"] for t in events})==n
            and dict(Counter(t["result"] for t in events))==e["results"]==
                {"shared" if shared else "initial build":n},"session events")
    require(e["reused"]==sum("setup_ns" not in t for t in events if t["result"]=="shared"),
            "wrong reuse count")
    for t in events:
        require(t["mode"]==("nested" if grouped else "single"),"routing")
        if shared:
            require(bool(t.get("guarded"))==grouped and t["slot"] in (0,1)
                    and pos(t["trial_ns"]) and t["trial_ns"]<=t["ns"]<=e["ns"]
                    and ("check_ns" in t) is checked,"wrong parser")
            if checked or not grouped:
                require(t["object"] in {product[f] for f in FILES},"different object")
    return shared


def run(r,d,checked):
    depth,minimum = VARIANTS[r["side"]]
    grouped = minimum==2
    s = r["report"]
    require(s["jobs"]==2 and s["minimum"]==minimum and s["check"] is checked and s["guards"]
            and s["version"]==LAB["version"] and s["interactive"] and s["overlap"] and not s["keep"]
            and s["mode"]=="edit" and 0<s["close_ns"]<=r["close_ns"]
            and len(s["steps"])==len(r["steps"])==3,"launcher options")
    for i,(t,e,p) in enumerate(zip(r["steps"],s["steps"],d["products"],strict=True)):
        intervals = t["ninja"]
        require(len(intervals)==(3 if not i else 2) and e["ns"]<=t["ns"]
                and all(0<=x<y for x,y in intervals) and intervals[-1][1]*10**6<=t["ns"]+2*10**6
                and max(y for _,y in intervals[:-1])<=intervals[-1][0]
                and t["products"]==edits.fingerprint(p),"Ninja evidence")
        if not i:
            common,_ = timing(intervals[:2])
            require((common>0)==(depth==2),"wrong compile pool")
        active = step(e,p,not i,grouped,checked)
        memory = t["idle"]
        require(0<=memory["count"]<=4 and 0<=memory["pss_kib"]
                and (memory["count"]>0)==(memory["pss_kib"]>0)==bool(active),"idle state")


def metrics(d):
    rows = {}
    for side in ORDERS[d["mode"]][0]:
        runs = [r for r in d["runs"] if r["side"]==side]
        vals = [pool.totals(r) for r in runs]
        overlap = median(timing(r["steps"][0]["ninja"][:2])[0] for r in runs)
        hits = [r["report"]["steps"][0]["reused"] for r in runs]
        mem = median(max(t["idle"]["pss_kib"] for t in r["steps"]) for r in runs)
        rows[side] = [*(round(median(u[i] for u in vals)/1e9,3) for i in range(3)),
                      overlap,sum(hits),round(mem/1024,1)]
    return rows


def validate(d,mode):
    settings(d,mode)
    for r in d["runs"]:
        run(r,d,mode=="check")


def verify():
    index = json.loads((RESULTS/"identity.json").read_bytes())
    require(set(index)==set(ORDERS)=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"reports")
    flags = set()
    for mode,key in index.items():
        raw = gzip.decompress((RESULTS/(mode+".json.gz")).read_bytes())
        require(digest(raw)==key and not audit.PRIVATE.search(raw),"changed report")
        d = json.loads(raw)
        validate(d,mode)
        flags.add(d["options"])
        print(mode, metrics(d))
    require(len(flags)==1,"different command flags")


if __name__=="__main__":
    verify()
