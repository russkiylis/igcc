#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Execute complete, paired sdktool edit sessions with and without an early assembler."""
from argparse import ArgumentParser
import gzip
import json
import os
from pathlib import Path
import shutil
from statistics import median
import sys
from tempfile import TemporaryDirectory

import pipe_image as pipe
from pipe_image import HERE, need, digest
sys.path.insert(0,str(HERE.parent/"dwarf"))
import session_bench as b

ORDERS={
    "pilot":(("serial","stream"),),
    "balanced":(("serial","stream"),("stream","serial"),("stream","serial"),("serial","stream")),
    "checked":(("checked",),),
}


def scripts():
    return {**b.scripts(),**{"experiments/overlap/"+k:digest((HERE/k).read_bytes())
                              for k in ("pipeline.py","pipe_image.py","app_overlap.py")}}


def validate(report,key):
    stream=key!="serial"
    checked=key=="checked"
    need(report["version"]==(pipe.VERSION if stream else pipe.ORIGINAL) and report["jobs"]==2
         and report["mode"]=="edit" and report["interactive"] and report["check"]==checked
         and len(report["steps"])==13,"session identity")
    for i,step in enumerate(report["steps"]):
        launched,served=(1,1) if i else (25,17)
        need(step["launched"]==launched and step["served"]==served and step["direct"]==launched-served
             and step["status"]==0 and step["verified"]==served*checked,"session output")
        if i:
            e,=step["events"]
            method="single" if b.fname(i)==b.MAIN else "nested"
            need(e["result"]=="shared" and e["mode"]==method and step["reused"]==int(i>1),
                 "unexpected editor state")
        for event in step["events"]:
            enabled=bool(stream and i and b.fname(i)==b.MAIN)
            need(("early_bytes" in event)==enabled,"assembler path")
            if enabled:
                need(0<=event["early_bytes"]<=event["bytes"] and event["bytes"]>0 and event["polls"]>0
                     and 0<event["first_ns"]<event["trial_ns"] and
                     0<event["compare_ns"]<event["assemble_ns"],"assembler data")


def one(root,src,seq,image,key,profile,doc):
    folder=root/"build"
    targets,options=b.setup(root,folder,src,b.CXX,image,profile)
    need(doc.setdefault("options",options)==options,"compiler arguments changed")
    target,=(name for name in targets if name.endswith("/"+b.MAIN+".o"))
    command=["/usr/bin/python3","-IB",image/"usr/lib/igcc-lab/entry.py","edit",folder]
    record=dict(side=key,steps=[],close_ns=0)
    log=folder/".ninja_log"
    previous=log.read_bytes() if log.exists() else b""
    app=None
    with b.edits.builder(root,folder,key,record,interactive_command=command) as build:
        for i,(name,_,content) in enumerate([("","",b""),*seq]):
            if i:
                (src/name).write_bytes(content)
            ns=build()
            later=log.read_bytes()
            ninja=b.edits.intervals(b.edits.recent(previous,later),"sdktool")
            previous=later
            need(ninja["edges"]["compile"]==(1 if i else 25) and ninja["edges"]["link"]==1,
                 "unexpected steps")
            current=b.outputs(folder,targets)
            if name==b.MAIN:
                b.f.verify_change(app,current,target)
            elif name==b.LIBRARY:
                b.edits.product_change(app,current,name)
            if not doc["runs"]:
                doc["products"].append(current)
            standard=doc["products"][i]
            need(standard==current,("different build",key,i,[k for k in standard if standard[k]!=current[k]]))
            record["steps"].append(dict(ns=ns,products=b.edits.fingerprint(current),ninja=ninja))
            app=current
    validate(record["report"],key)
    doc["runs"].append(record)
    print(key,profile,"cold, edits, full",*(round(x/1e9,4) for x in b.totals(record)),flush=True)
    shutil.rmtree(folder)


def summarize(doc):
    for side in ORDERS[doc["mode"]][0]:
        group=[row for row in doc["runs"] if row["side"]==side]
        data=[b.totals(row) for row in group]
        times=[round(median(samples)/1e9,4) for samples in zip(*data)]
        single=[sum(t["ns"] for t,n in zip(r["steps"][1:],[e["file"] for e in doc["edits"]],strict=True)
                    if n==b.MAIN) for r in group]
        print(side,"sessions",len(group),"medians",*times,"main edits",round(median(single)/1e9,4),
              flush=True)


def collect(root,o):
    b.qml.ENV.update(QT_HASH_SEED="0",LC_ALL="C.UTF-8")
    src=b.extract(root,o.archive)
    inputs={name:(src/name).read_bytes() for name in (b.MAIN,b.LIBRARY)}
    seq=b.changes(inputs)
    doc=dict(format=1,mode=o.mode,jobs=2,profile=o.profile,flags=b.FLAGS[o.profile],
             source=b.prefixes.ARCHIVE_SHA,original={k:digest(v) for k,v in inputs.items()},
             reference=b.qml.compiler(b.CXX),scripts=scripts(),images={k:b.arch(v) for k,v in
             (("serial",o.base),("stream",o.trial))},runs=[],products=[],
             edits=[dict(file=n,change=c,source=digest(v)) for n,c,v in seq])
    need(all(t["compiler"]["cc1plus"]==pipe.HASH for t in doc["images"].values()),"changed compiler")
    for order in ORDERS[o.mode]:
        for key in order:
            for name,data in inputs.items():
                (src/name).write_bytes(data)
                os.utime(src/name,(b.edits.EPOCH,b.edits.EPOCH))
            one(root,src,seq,o.base if key=="serial" else o.trial,key,o.profile,doc)
    summarize(doc)
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for name in ("archive","base","trial","out"):
        cli.add_argument(name,type=Path)
    cli.add_argument("--mode",choices=ORDERS,default="pilot")
    cli.add_argument("--profile",choices=("default","none"),default="default")
    opts=cli.parse_args()
    need(not opts.out.exists(),"existing output")
    opts.base=opts.base.resolve(strict=True)
    opts.trial=opts.trial.resolve(strict=True)
    with TemporaryDirectory() as tmp:
        obj=collect(Path(tmp).resolve(),opts)
    with opts.out.open("xb") as f:
        f.write(gzip.compress((json.dumps(obj,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
