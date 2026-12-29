#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate session coverage, exact compiler inputs, compilation scopes and changed outputs."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys

from bench_guards import (HERE,NEXT,ARCHIVE,ORDERS,EDITS,base,digest,qt,require,scripts,sequence,show,
                          stage)
from stage_qt import sha,transform
sys.path.insert(0,str(HERE.parent/"plain"))
from verify_plain import read,machine as cpu,sha as pin

RESULTS=HERE/"results"


def positive(n):
    return type(n) is int and n>0


def session(row,*,release=None):
    side=row["side"]
    if side in ("plain","default"):
        require("report" not in row and row["close_ns"]==0,"unexpected launcher")
        return
    d=row["report"]
    old=side=="lab4"
    checked=side=="checked"
    require(d["jobs"]==2 and positive(row["close_ns"]) and d["minimum"]==3 and
            d["version"]==(stage.VERSION if old or release is None else release) and d["check"] is checked and d["interactive"] and d["overlap"]
            and d["mode"]=="edit" and len(d["steps"])==7 and positive(d["close_ns"]),"session flags")
    if release is not None and not old:
        require(d["guards"] is True and d["keep"] is False,"experimental header route")
    for i,step in enumerate(d["steps"]):
        n=1 if i else 12
        served=0 if old and i==0 else n
        require(step["candidates"]==12 and step["groups"]==(12 if old else 1) and
                step["launched"]==n and step["served"]==served and step["status"]==0 and
                step["verified"]==served*checked and step["direct"]==n-served and
                positive(step["ns"]) and step["reused_plan"]==bool(i),"session count")
        events=step["events"]
        require(len(events)==n and Counter(e["result"] for e in events)==step["results"] and
                all(e["mode"]==("single" if old else "nested") for e in events)
                and len({e["id"] for e in events})==len(events),"launcher events")
        ok=[e for e in events if e["result"]=="shared"]
        require(len(ok)==served and sum("setup_ns" not in e for e in ok)==step["reused"] and
                sum("check_ns" in e for e in ok)==step["verified"],"reported work")
        if not old:
            require(step["reused"]==(1 if i else 10),"extra parent setup")
        for e in ok:
            if release is not None and not old:
                require(e.get("guarded") is True,"event missing guarded header")
            require(positive(e["trial_ns"]),"clock")
            if checked:
                require(positive(e["check_ns"]) and pin(e["object"]),"checked object")
            if i:
                require(e.get("overlap") and 0<e["bytes"]<=192*1024*1024 and
                        0<=e["early_bytes"]<=e["bytes"] and positive(e["compare_ns"]),"pipe verification")
            else:
                require(not e.get("overlap"),"overlap on fresh build")


def validate(d,mode,ids,changes,*,runner=None,release=None):
    require((runner is None)==(release is None),"paired runner and session version")
    expected=scripts() if runner is None else runner.scripts()
    order=ORDERS[mode] if runner is None else runner.ORDERS[mode]
    if runner is None:
        require(d["rebase"]==ids["rebase"],"file tracker")
    require(d["format"]==1 and d["mode"]==mode and d["jobs"]==2 and d["scripts"]==expected and
            d["client"]==ids["client"] and d["compiler"]=={k:cpu(v) for k,v in ids["compiler"].items()}
            and d["runtime"]==ids["runtime"] and d["options"]==ids["options"] and
            d["changes"]==changes,"benchmark setup")
    q=d["qt"]
    require(q["revision"]==qt.REV and q["source"]==qt.SOURCE and q["qt_inputs"]==sha(Path(qt.__file__))
            and q["flags"]==[*base.FLAGS,"-g",*base.DEFINES] and q["modules"]==list(base.MODULES)
            and q["moc"].endswith("6.8.2") and set(q["generated"])==set(qt.UNITS)
            and all(map(pin,q["generated"].values())) and pin(q["predefs"]),"Qt inputs")
    require(len(d["products"])==7 and [x["side"] for x in d["runs"]]==[v for t in order for v in t],
            "build order")
    for i,items in enumerate(d["products"]):
        require(set(items)==qt.CPP|{ARCHIVE} and all(map(pin,items.values())),"product hashes")
        if i:
            require({k for k in items if items[k]!=d["products"][i-1][k]}=={ARCHIVE,changes[i-1][0]},
                    "unexpected target changes")
    for run in d["runs"]:
        session(run,release=release)
        require(len(run["steps"])==7,"edits")
        for i,s in enumerate(run["steps"]):
            require(positive(s["wall"]) and positive(s["archive_ms"]) and
                    len(s["compile_ms"])==(1 if i else 12) and all(map(positive,s["compile_ms"])),"edge clocks")
    show(d["runs"])


def check_changes(doc,ids,*,release=None):
    import changes as scenario
    require(doc["format"]==1 and doc["script"]==sha(HERE/"changes.py") and doc["scripts"]==scripts()
            and doc["runtime"]==ids["runtime"] and doc["client"]==ids["client"] and
            doc["compiler"]==cpu(ids["compiler"]["trial"]) and set(doc["cases"])=={".h","_p.h"},
            "change test inputs")
    count=0
    for suffix,row in doc["cases"].items():
        products=row["products"]
        require(len(products)==len(scenario.STEPS) and
                all(len(p)==4 and all(map(pin,p)) for p in products) and
                products[0]==products[1] and products[2][0]!=products[1][0] and
                products[2][-1]!=products[1][-1],"link, debug objects and executable")
        require([v["side"] for v in row["runs"]]==["default","trial","checked"],"change order")
        for run in row["runs"]:
            require(run["values"]==list(scenario.VALUES),"incorrect executable")
            count+=len(run["values"])
            if run["side"]=="default":
                continue
            d=run["report"]
            checked=run["side"]=="checked"
            if release is not None:
                require(d["version"]==release and d["guards"] is True and d["keep"] is False
                        and all(e.get("guarded") for e in d["steps"][0]["events"]),"guarded route")
            require(d["mode"]=="edit" and d["jobs"]==2 and d["overlap"] and d["check"] is checked and
                    len(d["steps"])==len(scenario.STEPS) and d["steps"][0]["served"]==3 and
                    d["steps"][0]["groups"]==1,"change session")
            for name,step in zip(scenario.STEPS,d["steps"],strict=True):
                events=step["events"]
                require(step["status"]==0 and step["launched"]==len(events)>0 and
                        step["served"]+step["direct"]==step["launched"] and
                        step["verified"]==step["served"]*checked and not step["results"].get("mismatch")
                        and Counter(e["result"] for e in events)==step["results"],"unexpected decision")
                if name in ("redirect","guard"):
                    require(step["direct"]>0,("missing fallback",name))
                print(suffix,run["side"],name,step["results"])
    print(count,"executions across guarded header changes")


def verify(source=None,fast=None):
    meta=json.loads((RESULTS/"identity.json").read_bytes())
    release=json.loads((NEXT/"debug/results/identity.json").read_bytes())
    guard=json.loads((HERE.parent/"guarded/results/identity.json").read_bytes())
    runtime=stage.hashes()
    runtime["planner.py"]=digest(transform((NEXT/"debug/runtime/planner.py").read_text()).encode())
    runtime["route.py"]=sha(HERE/"route.py")
    runtime.update({k:sha(NEXT/"lab"/k) for k in ("cxx","nested")})
    require(meta["format"]==1 and meta["client"]==release["client"] and meta["runtime"]==runtime and
            meta["compiler"]["plain"]==base.PLAIN and meta["compiler"]["lab4"]==release["cc1plus"] and
            meta["compiler"]["reference"]==release["reference"] and len(set(meta["compiler"].values()))==4
            and meta["precursor"]==guard["compiler"] and meta["profile"]==release["editor_fdata"]
            and pin(meta["options"]),"compiler controls")
    before=meta["rebase"]
    require(pin(before["compiler"]) and before["compiler"] not in (*meta["compiler"].values(),meta["precursor"])
            and before["profile"]==meta["profile"] and before["lexer"]==guard["units"]["lex"] and
            before["files"]=="0225fcfb6172e42fad3bc19eab01e3b8cdf510c85f61b3ab1e2c5be7b4518877",
            "missing corrected file tracker or wrong BOLT profile")
    if fast:
        import rebase
        raw=(fast/"files.cc").read_bytes()
        current=rebase.history.generate(raw,"resolved")
        first=rebase.prepare.files(raw.decode()).encode()
        require(digest(first)==guard["units"]["files"] and
                digest(rebase.rebuild(raw,current,first))==before["files"],"file tracker reconstruction")
    require(set(meta["reports"])==(set(ORDERS)|{"changes"})=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"reports")
    check_changes(read(RESULTS,"changes",meta),meta)
    changes=meta["changes"]
    require([q[0] for q in changes]==[x[0] for x in EDITS] and all(pin(q[1]) for q in changes),"changes")
    if source:
        require(qt.checksum(source)==qt.SOURCE and changes==[[k,digest(body)] for k,body in sequence(source)[1]],
                "source reconstruction")
    for mode in ORDERS:
        print(mode)
        validate(read(RESULTS,mode,meta),mode,meta,changes)


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path)
    p.add_argument("--fast",type=Path)
    args=p.parse_args()
    verify(args.source,args.fast)
