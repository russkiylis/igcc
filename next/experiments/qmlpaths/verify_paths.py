#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify matched options, actual compiler work, generated files, link and offscreen QML output."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
import re

from bench_paths import (HERE,NEXT,CHANGES,COUNT,ORDERS,REL,qml,
                         digest,edits,input_id,require,scripts,show)
from inputs import manifest
from time_qt import PLAIN

RESULTS=HERE/"results"


def pin(value):
    return isinstance(value,str) and bool(re.fullmatch("[a-f0-9]{64}",value))


def positive(n):
    return type(n) is int and n>0


def check_run(row,targets,*,version="0.5.1~lab4"):
    side=row["side"]
    active=side not in ("plain","default")
    trial=side in ("checked","extended")
    require(len(row["steps"])==5 and ("report" in row)==active,"session shape")
    if active:
        r=row["report"]
        require(positive(row["close_ns"]) and r["mode"]=="edit" and r["version"]==version
                and r["jobs"]==2 and r["minimum"]==3 and r["check"]==(side=="checked")
                and len(r["steps"])==5 and r["interactive"] and not r["overlap"],"options")
    else:
        require(row["close_ns"]==0,"unexpected client")
    for i,step in enumerate(row["steps"]):
        ninja=step["ninja"]
        calls=2 if i else targets
        require(positive(step["wall"]) and ninja["edges"]["compile"]==calls and
                ninja["edges"]["link"]==1 and positive(ninja["ms"]["compile"]) and
                positive(ninja["ms"]["link"]),"Ninja jobs")
        if active:
            s=r["steps"][i]
            n=(1 if i else COUNT) if trial else 0
            require(not s["status"] and s["launched"]==calls and s["served"]==n and
                    s["direct"]==calls-n and s["verified"]==(n if side=="checked" else 0) and
                    s["reused"]==((1 if i else COUNT-2) if trial else 0)
                    and not s["results"].get("mismatch") and s["reused_plan"]==bool(i),"coverage")
            ok=[e for e in s["events"] if e["result"]=="shared"]
            require(Counter(e["result"] for e in s["events"])==s["results"] and
                    len(ok)==len({e["id"] for e in ok})==n and
                    all(e["mode"]=="qml" and positive(e["trial_ns"]) for e in ok) and
                    sum("setup_ns" not in e for e in ok)==s["reused"] and
                    sum("check_ns" in e for e in ok)==s["verified"],"worker details")


def products(records,names,changes):
    require(len(records)==5,"all build steps")
    original=manifest()
    hashes={k:original[k] for k in names}
    labels={k[:-4]+"_qml.cpp" for k in names}
    for i,p in enumerate(records):
        if i:
            k,sig=changes[i-1]
            prev=records[i-1]
            hashes[k]=sig
            target=k[:-4]+"_qml.cpp"
            require(p["binary"]!=prev["binary"] and p["probe"]!=prev["probe"] and
                    {x for x in labels if prev["generated"][x]!=p["generated"][x]}=={target}
                    and p["objects"].keys()==prev["objects"].keys(),"real edit")
            changed=[key for key,obj in p["objects"].items() if obj["obj"]!=prev["objects"][key]["obj"]]
            require(len(changed)<=2 and any(x.endswith("/"+target+".o") for x in changed),"object edits")
        expected="".join(f"{name} {hashes[name]}\n" for name in names)+"Action.qml ready\nButton.qml ready\n"
        require(p["probe"]==digest(expected.encode()) and pin(p["binary"]) and
                set(p["generated"])==labels and all(map(pin,p["generated"].values())) and
                len(p["objects"])>=COUNT and all(pin(x["obj"]) and pin(x["deps"]) and positive(x["count"])
                for x in p["objects"].values()),"linked application")
    return len(records[0]["objects"])


def verify(sources=None):
    meta=json.loads((RESULTS/"identity.json").read_bytes())
    identity=json.loads((NEXT/"debug/results/identity.json").read_bytes())
    runtime={k:identity["inputs"]["runtime/"+k+".py"] for k in ("session","planner","editor")}
    runtime["routes"]=input_id(NEXT/"launch/routes.py")
    compilers={"plain":PLAIN,"exp2":identity["reference"],"lab4":identity["cc1plus"]}
    names=list(manifest())[:COUNT]
    changes=meta["changes"]
    require(meta["format"]==1 and pin(meta["options"]) and [x[0] for x in changes]==list(CHANGES)
            and all(pin(v) and v!=manifest()[k] for k,v in changes) and
            set(meta["reports"])==set(ORDERS)=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"evidence")
    if sources:
        require(qml.check(sources)[:COUNT]==names and changes==[[k,digest(
            edits.changes(k,(sources/k).read_bytes())[str(i//2+1)])] for i,k in enumerate(CHANGES)],
            "original files and edits")
    for mode,order in ORDERS.items():
        raw=gzip.decompress((RESULTS/(mode+".json.gz")).read_bytes())
        require(digest(raw)==meta["reports"][mode] and not re.search(rb"/(home|tmp|work|Users)/|192\.168\.",raw),
                "report hash")
        d=json.loads(raw)
        require(d["mode"]==mode and d["format"]==1 and d["jobs"]==2 and d["scripts"]==scripts()
                and d["names"]==names and d["options"]==meta["options"] and d["changes"]==changes
                and d["client"]==identity["client"] and d["runtime"]==runtime and
                d["compiler"]=={k:dict(target="x86_64-linux-gnu",cc1plus=v) for k,v in compilers.items()}
                and [r["side"] for r in d["runs"]]==[v for group in order for v in group],"inputs or rotation")
        n=products(d["products"],names,changes)
        for r in d["runs"]:
            check_run(r,n)
        print(mode,REL,n,"objects")
        show(d["runs"])


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--sources",type=Path)
    verify(cli.parse_args().sources)
