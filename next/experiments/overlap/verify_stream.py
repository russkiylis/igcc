#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check each assembly transport, edit pair, CMake step and executable offline."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
from statistics import median
import sys

HERE=Path(__file__).resolve().parent
RESULTS=HERE/"results"
sys.path.insert(0,str(HERE.parent/"dwarf"))
import check_apps as apps
from check_trials import image, machine, positive, read, LAB
import app_overlap as a
from pipe_image import digest, need
import time_overlap as t
import verify_depth as depth
import pipeline

UNITS={"pilot":(2,("main-debug","tasks","main")),"timing":(8,t.CASES)}
BUILDS={"app-pilot":("pilot","default"),"app-default":("balanced","default"),
        "app-none":("balanced","none"),"check-default":("checked","default"),
        "check-none":("checked","none")}


def clocks(r,overlap):
    need(all(positive(r[k]) for k in ("ns","child_cpu","frontend_ns","assemble_ns","minor_faults",
                                      "maxrss_kib","user_us","system_us")),"missing timer")
    total=r["frontend_ns"]+r["assemble_ns"]
    if overlap:
        need(0<r["early_bytes"]<=r["bytes"]<=pipeline.CAP and positive(r["polls"])
             and positive(r["compare_ns"]) and 0<r["first_ns"]<r["frontend_ns"],"stream counters")
        total+=r["compare_ns"]
    else:
        need(not {"early_bytes","bytes","compare_ns","first_ns","polls"}.intersection(r),"serial counters")
    need(r["ns"]==total,"phase accounting")


def unit(doc,rounds,names):
    need(doc["format"]==1 and doc["gap_ms"]==4 and doc["engine"]==machine(LAB["cc1plus"])
         and doc["reference"]==machine(LAB["reference"]) and doc["rounds"]==rounds
         and doc["archive"]==t.prefixes.ARCHIVE_SHA and doc["qt"]==t.tasks.PIN
         and doc["scripts"]=={p:digest((HERE/p).read_bytes()) for p in t.FILES}
         and set(doc["cases"])==set(names),"unit identity")
    states={}
    depth.check(depth.read("pilot")[0],1,3,states)
    for name,item in doc["cases"].items():
        pin=depth.CASES[name]
        controls=item["controls"]
        need(positive(item["setup"]) and item["cut"]==pin["cuts"][0] and item["sources"]==pin["inputs"]
             and (item["flags"],(item["tokens"],item["prefix"]))==states[name][:2],"input or boundary")
        need(len(item["rows"])==rounds and len(controls)==len({r["obj"] for r in controls})==
             min(6,rounds+1),"coverage")
        for r in controls:
            depth.control(r)
        for i,r in enumerate([item["warmup"],*item["rows"]],start=-1):
            index=0 if i<0 else i%5+1
            need(r["index"]==index and r["order"]==t.order(i),"pair order")
            for side in t.SIDES:
                clocks(r[side],side=="stream")
                need(r[side]["product"]==controls[index],"wrong object, depfile or diagnostics")


def images():
    serial=apps.runtime(a.pipe.HASH,True)
    editor=apps.editor
    stream=deepcopy(serial)
    stream["version"]="igcc-lab "+a.pipe.VERSION
    inputs={"editor.py":(editor.HERE/"editor.py").read_bytes(),"focus.py":editor.focus().encode(),
            "session.py":image.transform("session.py",editor.session().encode())}
    for name,data in inputs.items():
        need(digest(data)==serial["runtime"][name],"serial runtime")
        stream["runtime"][name]=digest(a.pipe.transform(name,data))
    stream["runtime"]["pipeline.py"]=digest(a.pipe.pipeline())
    return dict(serial=serial,stream=stream)


def coverage(row,profile):
    a.validate(row["report"],row["side"])
    for step in row["report"]["steps"]:
        for event in step["events"]:
            if "early_bytes" in event:
                need(0<event["early_bytes"]<=event["bytes"]<=pipeline.CAP and
                     event["first_ns"]<event["frontend_ns"],"no early assembly")


def recipe():
    flags=read("flags",RESULTS)
    options=flags["options"]
    need(flags["format"]==1 and flags["count"]==25 and flags["source"]==t.prefixes.ARCHIVE_SHA
         and flags["script"]==digest((HERE/"flags.py").read_bytes()) and flags["scripts"]==a.b.scripts()
         and flags["differences"]==[[["-DQT_NO_DEBUG"],[]]],"CMake Debug recipe")
    need(options["empty"]==read("lean",apps.editor.RESULTS)["options"]
         and options["default"]==read("debug",apps.editor.RESULTS)["options"] and
         options["none"]=="6434b695d3112e3d0cf1383a523c331b5e5ed1116a93d9188daba17842c4c425",
         "changed compilation commands")
    return options


def build(doc,mode,profile):
    need(doc["format"]==1 and doc["mode"]==mode and doc["profile"]==profile and
         doc["flags"]==a.b.FLAGS[profile] and doc["jobs"]==2 and doc["images"]==images() and
         doc["scripts"]==a.scripts() and doc["reference"]==machine(LAB["reference"]),"app identity")
    ref=read("debug" if profile=="default" else "lean",apps.editor.RESULTS)
    need(all(doc[k]==ref[k] for k in ("source","edits","original")) and doc["options"]==recipe()[profile],
         "changed edit sequence or options")
    need([t["side"] for t in doc["runs"]]==[s for group in a.ORDERS[mode] for s in group],"session order")
    hashes=apps.products(doc)
    for row in doc["runs"]:
        apps.steps(doc,row,hashes,coverage)


def summarize(doc):
    if doc["mode"]!="balanced":
        a.summarize(doc)
        return
    groups={}
    for trial in doc["runs"]:
        group=groups.setdefault(trial["side"],[])
        series=trial["steps"]
        main=sum(r["ns"] for i,r in enumerate(series) if i and a.b.fname(i)==a.b.MAIN)
        group.append((*a.b.totals(trial),main))
    for i,title in enumerate(("cold","12 edits","session","8 main edits")):
        left,right=([group[i] for group in groups[k]] for k in ("serial","stream"))
        ratios=[b/a for a,b in zip(left,right,strict=True)]
        print(doc["profile"],title,round(median(left)/1e9,4),"->",round(median(right)/1e9,4),
              f"({median(ratios)-1:+.2%})",sum(x<1 for x in ratios),"of",len(ratios),"faster")


def verify():
    index=json.loads((RESULTS/"identity.json").read_bytes())
    records=set(UNITS)|set(BUILDS)|{"flags"}
    need(index["format"]==1 and set(index["reports"])==records==
         {p.name[:-8] for p in RESULTS.glob("*.json.gz")},"reports")
    for key,h in index["reports"].items():
        need(digest(gzip.decompress((RESULTS/(key+".json.gz")).read_bytes()))==h,"changed report "+key)
    for name,params in UNITS.items():
        doc=read(name,RESULTS)
        unit(doc,*params)
        for k,case in doc["cases"].items():
            t.summary(k,case["rows"])
    for name,params in BUILDS.items():
        doc=read(name,RESULTS)
        build(doc,*params)
        summarize(doc)


if __name__=="__main__":
    verify()
