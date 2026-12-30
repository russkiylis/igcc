#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check ABBA scheduling, output identity, slot lifetimes and idle PSS in the trim experiment."""
import gzip
import json
from statistics import median
from unittest.mock import patch

import trim_study as bench
from verify_scale import HERE, RESULTS, audit, validate, digest, need, scale, INVARIANT
from time_angle import ORDERS, totals

BASE=HERE/"trim/results"


def check(data,jobs):
    need(data["scale"]==digest((HERE/"scale.py").read_bytes()) and
         data["builder"]==digest(bench.recipe(jobs)) and data["mode"]=="first" and
         data["experiment"]==digest((HERE/"trim_study.py").read_bytes()),"test recipe")
    control=json.load(gzip.open(RESULTS/"first.json.gz"))
    for k in INVARIANT:
        if k!="runtime":
            need(control[k]==data[k],"different "+k)
    s=bench.inject(bench.a.assemble.contents()["session.py"].decode())
    ext={"session.py":digest(s.encode()),"trim.py":digest(bench.TRIM.read_bytes())}
    with patch.dict(ORDERS,first=bench.PAIRS):
        validate(data,"first",jobs,ext)
    for row,trim in zip(data["runs"],bench.ORDER,strict=True):
        need(row["trim"] is trim,"ABBA order")
        for t,ev in zip(row["steps"],row["report"]["steps"],strict=True):
            need(("trimmed" in ev)==trim and 0<=ev.get("trimmed",0)<jobs,"slot count")
        if trim:
            need(row["report"]["steps"][0]["trimmed"]>0,"no duplicates")
    return metrics(data)


def metrics(data):
    result={}
    for choice in (False,True):
        selected=[row for row in data["runs"] if row["trim"] is choice]
        times=list(zip(*(totals(r) for r in selected)))
        idle=[max(t["idle"]["pss_kib"] for t in r["steps"]) for r in selected]
        result["trim" if choice else "keep"]=[*(round(median(t)/1e9,3) for t in times),
              round(median(idle)/1024,1),[r["report"]["steps"][0].get("trimmed",0) for r in selected]]
    return result


def verify():
    index=json.loads((BASE/"identity.json").read_text())
    need(set(index)=={"j2-first","j12-first"}=={p.name[:-8] for p in BASE.glob("*.json.gz")},
         "timing set")
    for f,h in index.items():
        raw=gzip.decompress((BASE/(f+".json.gz")).read_bytes())
        jobs=int(f.split("-")[0][1:])
        need(f==f"j{jobs}-first" and jobs in (2,12) and digest(raw)==h and not audit.PRIVATE.search(raw),
             "unexpected report")
        print(jobs,check(json.loads(raw),jobs))


if __name__=="__main__":
    verify()
