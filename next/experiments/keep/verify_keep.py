#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the kept input, extra memory and build results against the lab4 workload."""
import gzip
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
RESULTS=HERE/"results"
sys.path.insert(0,str(HERE.parents[1]/"debug"))
import app_checks as apps
from app_checks import positive,transport
from bench_keep import ORDERS,builds,check,digest,need,scripts,summary


def examine(doc,ref,mode):
    keys=("format","jobs","project","profile","image","reference","options","scripts","source","original","edits")
    need(doc["mode"]==mode and doc["retention"]==scripts() and doc["scripts"]==builds.scripts() and
         all(doc[k]==ref[k] for k in keys),"changed compiler or commands")
    need([v["side"] for v in doc["runs"]]==[t for seq in ORDERS[mode] for t in seq],"trial order")
    ids=apps.products(doc,ref)
    for row in doc["runs"]:
        if row["side"]=="live":
            apps.check_trial(doc,row,ids)
            continue
        check(row,doc["project"],doc["profile"])
        verified=row["side"]=="checked"
        d=row["report"]
        need(d["format"]==1 and d["minimum"]==3 and 0<d["close_ns"]<=row["close_ns"],"report")
        for i,(s,item,sig,artifacts) in enumerate(zip(d["steps"],row["steps"],ids,doc["products"],strict=True)):
            edges=item["ninja"]["edges"]
            ms=item["ninja"]["ms"]
            need(item["products"]==sig and edges["compile"]==(1 if i else 25) and edges["link"]==1
                 and all(map(positive,ms.values())) and 0<sum(ms.values())*1000000<=item["ns"]+2000000,
                 "wrong inputs or timing")
            need(0<s["plan_ns"]<=s["ns"]<=item["ns"] and s["reused_plan"]==bool(i) and
                 len({e["id"] for e in s["events"]})==len(s["events"]),"session timings")
            accepted=[e for e in s["events"] if e["result"]=="shared"]
            need(s["reused"]==sum("setup_ns" not in e for e in accepted),"setup count")
            for e in accepted:
                transport(e)
                need(e["trial_ns"]==e["frontend_ns"]+e["assemble_ns"] and positive(e["trial_ns"]) and
                     ("check_ns" in e) is verified and
                     e["trial_ns"]+e.get("setup_ns",0)+e.get("check_ns",0)<=e["ns"]<=s["ns"],"clocks")
                if "setup_ns" in e:
                    need(all(positive(e[k]) for k in ("tokens","rss_kib","setup_ns")),"parent metrics")
                if e.get("kept_file") or verified:
                    targets=[k for k,v in artifacts["objects"].items() if v["obj"]==e["object"]]
                    need(targets and (not e.get("kept_file") or any(k.endswith("/main.cpp.o") for k in targets)),
                         "wrong object")
    print(mode)
    summary(doc)


def verify():
    pins=json.loads((RESULTS/"identity.json").read_bytes())
    need(set(pins)==set(ORDERS)=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"reports")
    ref=apps.read("sdktool-debug-balanced",apps.RESULTS)
    for mode in ORDERS:
        raw=gzip.decompress((RESULTS/(mode+".json.gz")).read_bytes())
        need(digest(raw)==pins[mode] and
             not re.search(rb"/(work|tmp|home|Volumes|Users)/|ssh-ed25519|192\.168\.",raw),"record")
        examine(json.loads(raw),ref,mode)


if __name__=="__main__":
    verify()
