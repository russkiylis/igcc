#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check executable behavior, route coverage, and individual file reuse for a mixed project."""
from collections import Counter
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import mixed_cases as m
from mixed_cases import CLIENT,LIB,HERE,NEXT,need,sha,edits,assemble


def pin(v):
    return isinstance(v,str) and bool(re.fullmatch("[0-9a-f]{64}",v))


def check_report(d,side,verbose):
    guards=side!="ordinary"
    check=side=="checked"
    need(d["version"]==assemble.VERSION and d["format"]==1 and d["jobs"]==2 and d["minimum"]==3
         and d["mode"]=="edit" and d["overlap"] and d["interactive"] and d["guards"] is guards
         and d["check"] is check and d["keep"] and d["close_ns"]>0,"runtime choices")
    expected=1 if verbose else 13 if guards else 7
    groups=13 if verbose else 5 if guards else 9
    original={}
    verified=0
    for i,(s,key) in enumerate(zip(d["steps"],("",*m.CHANGES),strict=True)):
        n=1 if i else 13
        served=1 if i else expected
        events=s["events"]
        need(s["served"]==served and s["launched"]==len(events)==n and s["direct"]==n-served and
             s["status"]==0 and s["verified"]==served*check and s["reused_plan"]==bool(i) and
             s["groups"]==groups and s["candidates"]==13 and s["plan_ns"]>0 and s["ns"]>0,
             ("session counters",i,key,s["results"]))
        need(len({e["id"] for e in events})==n and Counter(e["result"] for e in events)==s["results"]
             and set(s["results"])<={"initial build","shared"},"unexpected fallback")
        verified+=s["verified"]
        n_guarded=6 if not i else int(key.startswith(("public/","private/")))
        need(sum(bool(e.get("guarded")) for e in events)==(n_guarded if guards and not verbose else 0),
             "guarded header selection")
        need(sum(bool(e.get("kept_file")) for e in events)==int(not i or key=="main"),"selected file")
        for e in events:
            sig=(e["mode"],bool(e.get("kept_file")),bool(e.get("guarded")))
            if not i:
                original[e["id"]]=sig
            need(original.get(e["id"])==sig,"route changed between steps")
            if e.get("kept_file"):
                need(e["mode"]=="single" and e["slot"]==2 and ("setup_ns" in e)==(not i),
                     "selected parser discarded")
            if e.get("guarded"):
                need(e["mode"]=="nested" and e["result"]=="shared","missing guarded object")
            if e["result"]=="shared":
                need(0<e["trial_ns"]<=e["ns"]<=s["ns"] and ("check_ns" in e)==check and
                     (not check or (pin(e["object"]) and e["check_ns"]>0)),"object verification")
    return verified


def validate(d,image,full):
    need(d["format"]==1 and d["full"] is full and d["version"]==assemble.VERSION and
         d["runtime"]==assemble.hashes()==image["runtime"] and d["compiler"]==image["compiler"]
         and d["client"]==CLIENT==image["client"] and d["builder"]==sha(Path(edits.__file__)) and
         d["runner"]==sha(Path(m.__file__)),"image and script inputs")
    with TemporaryDirectory() as name:
        src=Path(name).resolve()/"src"
        files=m.setup(src)
        need(d["inputs"]=={p.relative_to(src).as_posix():sha(p) for p in src.rglob("*") if p.is_file()},
             "generated inputs")
        expected=list(m.sequence(src))
    need(expected==list(range(12,22)),"unexpected program")
    tests=checked=0
    for case,flags in zip(d["cases"],m.FLAGS if full else (m.FLAGS[4],),strict=True):
        need(case["flags"]==list(flags),"flag variants")
        for i,(p,key) in enumerate(zip(case["products"],("",*m.CHANGES),strict=True)):
            need(set(p)=={m.EXE,*files} and all(map(pin,p.values())),"build outputs")
            if i:
                need({k for k in p if p[k]!=previous[k]}=={m.EXE,key+".cpp"},"wrong binary change")
            previous=p
        for r,side in zip(case["runs"],("default","ordinary","trial","checked"),strict=True):
            need(r["side"]==side and r["values"]==expected,"runtime results")
            if side!="default":
                checked+=check_report(r["report"],side,"-g3" in flags)
            else:
                need("report" not in r,"unexpected session")
            tests+=len(expected)
    print("mixed",tests,"program executions",checked,"direct comparisons")
