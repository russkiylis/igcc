# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline checks for accepted files, rejected states, debug lines and diagnostic recovery."""
from collections import Counter
import re
from pathlib import Path

from stage import VERSION, need
import switches as sw
import smoke


def sha(s):
    return isinstance(s,str) and re.fullmatch("[0-9a-f]{64}",s)


def positive(n):
    return type(n) is int and n>0


def transport(e):
    if not e.get("overlap"):
        need(not ({"early_bytes","bytes","compare_ns","first_ns","polls"} & e.keys()),
             "unexpected streaming data")
        return
    need(e["mode"]=="single" or (e["mode"]=="nested" and e["body"]),"unsafe switch")
    if e["result"]=="shared":
        need(0<=e["early_bytes"]<=e["bytes"]<=192*1024*1024 and e["bytes"]>0 and positive(e["polls"])
             and 0<e["first_ns"]<e["trial_ns"] and 0<e["compare_ns"]<e["assemble_ns"]
             and e["assemble_ns"]+e["frontend_ns"]==e["trial_ns"],"wrong stream result")


def check_row(r,expected,checked,failure,refresh):
    events=r["events"]
    need(r["results"]==expected==dict(Counter(e["result"] for e in events)) and
         r["served"]==expected.get("shared",0) and r["launched"]==sum(expected.values()) and
         r["served"]+r["direct"]==r["launched"] and r["verified"]==checked*r["served"] and
         bool(r["status"])==failure and r["reused_plan"] is not refresh and
         0<r["plan_ns"]<=r["ns"],"step results")
    need(r["reused"]==sum(e["result"]=="shared" and "setup_ns" not in e for e in events),
         "wrong parser reuse")
    for e in events:
        need(0<e["ns"]<=r["ns"] and re.fullmatch("[a-f0-9]{16}",e["id"]),"missing event")
        transport(e)
        if e["result"]=="shared":
            need(e["frontend_ns"]+e["assemble_ns"]==e["trial_ns"] and
                 0<e["trial_ns"]+e.get("check_ns",0)+e.get("setup_ns",0)<=e["ns"]
                 and ("check_ns" in e)==checked and
                 (not checked or positive(e["check_ns"]) and sha(e["object"])),"checked event")
        if e["result"] in ("diagnostic","changed search"):
            need(positive(e["diagnostic_bytes"]) and sha(e["diagnostic_sha256"]),
                 "missing diagnostic metadata")


def common(doc,engine,client,script):
    need(doc["format"]==1 and doc["script"]==smoke.digest(Path(script.__file__).read_bytes())
         and doc["cc1plus"]==engine and doc["launcher"]==client,"wrong program or script")


def basic(doc,engine,client):
    common(doc,engine,client,smoke)
    need([(s["jobs"],s["check"],s["overlap"]) for s in doc["sessions"]]==
         [(n,c,o) for n in (1,2) for c in (False,True) for o in (False,True)],"missing smoke test")
    verified=0
    for trial in doc["sessions"]:
        n,checked=trial["jobs"],trial["check"]
        enabled=trial["overlap"] and n==2
        answers=[14,15,17,20,50,51,52,None,53,54,55,55,55]
        if n==2:
            answers=[v+3 if v is not None and j>=3 else v for j,v in enumerate(answers)]
        need([r["answer"] for r in trial["steps"]]==answers,"program exit status")
        need(set(trial["products"])=={"main.cpp.o","extra.cpp.o","one.cpp.o","two.cpp.o","three.cpp.o","exe"}
             and all(map(sha,trial["products"].values())),"clean comparison")
        for i,record in enumerate(trial["steps"]):
            r=record["step"]
            expected={0:{"shared":3,"initial build":2},3:{"shared":n},4:{"changed search":1},
                      7:{"diagnostic":1},11:{},12:{"setup refused":1}}.get(i,{"shared":1})
            check_row(r,expected,checked,i==7,i in (0,9))
            verified+=r["verified"]
            active=sum(e.get("overlap",False) for e in r["events"])
            if enabled and 0<i<11:
                need(1<=active<=len(r["events"]),"unused overlap")
            else:
                need(not active,"overlap not available")
            if i in (4,7):
                need(r["events"][0]["status"]==(1 if i==7 else 125),"unexpected rejection")
    need(verified==46,"smoke verification count")
    print("104 steps, 46 verified compiles, 8 symlink changes and 8 recovered errors")


def nested(doc,engine,client):
    common(doc,engine,client,sw)
    need([(s["mode"],s["check"]) for s in doc["sessions"]]==
         [(m,c) for m in sw.FLAGS for c in (False,True)],"nested modes")
    verified=executed=locations=0
    for trial in doc["sessions"]:
        checked=trial["check"]
        d=trial["report"]
        need(d["format"]==1 and d["interactive"] and d["mode"]=="edit" and d["jobs"]==2 and
             d["version"]==VERSION and d["overlap"] and d["check"]==checked and positive(d["close_ns"])
             and len(d["steps"])==len(trial["steps"])==len(sw.DELTAS)+1==16,"nested session")
        values=[0,0,0]
        lines=["3"]*3
        binaries=set()
        old=None
        for i,(key,value,kind) in enumerate([(-1,0,"initial"),*sw.DELTAS]):
            r=d["steps"][i]
            outputs=trial["steps"][i]
            failed=kind in ("assembler","compiler")
            expected=({"initial build":1,"shared":3} if not i else
                      {"diagnostic":1} if kind in sw.MESSAGES else {"shared":1})
            check_row(r,expected,checked,failed,kind in ("initial","refresh"))
            verified+=r["verified"]
            if i:
                e,=r["events"]
                need(e["mode"]=="nested" and e["overlap"] and e["body"],"nested stream disabled")
                if kind in sw.MESSAGES:
                    need(e["status"]==int(failed),"warning or error")
            if failed:
                need(outputs is None,"failed edit used")
                continue
            if i:
                values[key]=value
                lines[key]="4" if kind=="warning" else "3"
            need(outputs["exit"]==sum(values)+3 and set(outputs["files"])==set(sw.NAMES)
                 and sha(outputs["exe"]) and outputs["exe"] not in binaries,"wrong executable")
            binaries.add(outputs["exe"])
            executed+=1
            for j,name in enumerate(sw.NAMES):
                f=outputs["files"][name]
                line="?" if trial["mode"]=="none" else lines[j]
                need(sha(f["object"]) and f["line"]==line,"wrong nested object or line")
                locations+=int(line!="?")
                if old:
                    need((f["object"]!=old["files"][name]["object"])==(key==j),"wrong rebuild")
                if j==key and checked and kind not in sw.MESSAGES:
                    need(e["object"]==f["object"],"reference object not installed")
            old=outputs
    need(verified==60 and executed==112 and locations==252,"incomplete nested checks")
    print("128 steps, 60 verified compiles, 112 executions, 252 debug locations and 24 diagnostics")
