#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the complete edit history, bindings to lab5 and idle residency observations."""
from collections import Counter
import gzip
import json
from pathlib import Path
import re
from statistics import median
import sys
from tempfile import TemporaryDirectory

import time_pool as trial
from time_pool import CONFIG, HERE, ORDERS, digest, edits, prefixes, require
sys.path.insert(0,str(HERE.parents[1]/"launch"))
import audit
from audit import pos, sha, compiler
from build_app import PLAIN

NEXT = HERE.parents[1]
RESULTS = HERE/"results"
LAB = json.loads((NEXT/"headers/results/package.json").read_bytes())
CLIENT = "bfad5f4fbf28eb1d48497fecfeae987543dee4f256e2e038b65b831e4a006764"


def edits_match(d, mode, original):
    files = trial.MARKERS
    changes = d["changes"]
    plan = trial.schedule(mode)
    require([(e["name"],e["step"]) for e in changes] == plan and set(d["originals"]) == set(files),
            "order of edits")
    hashes = list(d["originals"].values()) + [e["source"] for e in changes]
    require(len(set(hashes)) == len(files) + len(plan) and all(map(sha,hashes)), "repeated source")
    if original is not None:
        require({k:digest(v) for k,v in original.items()} == d["originals"]
                and all(digest(trial.change(original[e["name"]],e["name"],e["step"])) == e["source"]
                        for e in changes), "source bytes")


def products(d):
    history = d["products"]
    require(len(history)==1+len(d["changes"])==len({t["binary"] for t in history}), "missing link")
    for i,p in enumerate(history):
        require(sha(p["binary"]) and sha(p["help"]) and len(p["objects"])==25
                and len(p["archives"])==1 and all(map(sha,p["archives"].values()))
                and all(sha(o["obj"]) and sha(o["deps"]) and pos(o["count"]) for o in p["objects"].values()),
                "invalid product")
        if i:
            trial.delta(history[i-1],p,d["changes"][i-1]["name"])
    return [edits.fingerprint(p) for p in history]


def event_checks(s, elapsed, checked, indexes, initial, product):
    ev = s["events"]
    shared = [e for e in ev if e["result"]=="shared"]
    require(0 < s["plan_ns"] <= s["ns"] <= elapsed and s["status"]==0
            and s["reused_plan"] is not initial and s["launched"]==(25 if initial else 1)
            and s["direct"]+s["served"]==s["launched"] and s["verified"]==len(shared)*checked
            and len(ev)<=s["launched"] and len({e["id"] for e in ev})==len(ev)
            and all(re.fullmatch("[0-9a-f]{16}",e["id"]) for e in ev)
            and dict(Counter(e["result"] for e in ev))==s["results"]
            and set(s["results"]) <= {"shared","initial build"}, "event history")
    require(s["candidates"]==23 and s["groups"]==7 and len(shared)==(17 if initial else 1)
            and s["served"]==len(shared)
            and s["reused"]==sum("setup_ns" not in e for e in shared), "parser reuse")
    for e in shared:
        require(e["slot"] in indexes and (not initial or e["slot"] in (0,1))
                and pos(e["frontend_ns"]) and pos(e["assemble_ns"])
                and e["frontend_ns"]+e["assemble_ns"]==e["trial_ns"]
                and e["trial_ns"]+e.get("check_ns",0)+e.get("setup_ns",0)<=e["ns"]<=s["ns"]
                and ("check_ns" in e) is checked and (not checked or pos(e["check_ns"])), "worker timing")
        if "setup_ns" in e:
            require(all(pos(e[k]) for k in ("tokens","rss_kib","setup_ns")),"missing setup")
        if e.get("overlap"):
            require(not initial and e["mode"] in ("single","nested")
                    and 0<=e["early_bytes"]<=e["bytes"]<=192*1024*1024 and pos(e["polls"])
                    and 0<e["first_ns"]<e["trial_ns"] and 0<e["compare_ns"]<e["assemble_ns"],
                    "assembler stream")
        if checked or e["mode"]=="single":
            require(e["object"] in {p["obj"] for p in product["objects"].values()}, "wrong emitted object")


def check_run(run, d, fingerprints):
    side = run["side"]
    steps = run["steps"]
    require([s["products"] for s in steps]==fingerprints,"different program, archive or objects")
    interactive = side in CONFIG
    checked = d["mode"]=="check"
    require(("report" in run) is interactive and ("close_ns" in run) is interactive,"wrong run kind")
    if interactive:
        extra, minimum = CONFIG[side]
        indexes = {0,1} | set(range(3,3+extra))
        report = run["report"]
        require(report["format"]==1 and report["version"]==LAB["version"] and report["mode"]=="edit"
                and report["jobs"]==2 and report["minimum"]==minimum and report["interactive"]
                and report["overlap"] and report["check"] is checked and not report["keep"]
                and not report["guards"] and 0<report["close_ns"]<=run["close_ns"]
                and len(report["steps"])==len(steps),"editor settings")
    owners, sources = {}, {}
    for j,s in enumerate(steps):
        n = s["ninja"]
        e = n["edges"]
        require(pos(s["ns"]) and e["compile"]==(25 if not j else 1) and e["link"]==1
                and e.get("archive",0)==int(not j or d["changes"][j-1]["name"]!="main.cpp")
                and all(type(v) is int and v>=0 for v in n["ms"].values())
                and sum(n["ms"].values())*10**6 <= s["ns"]+2*10**6, "Ninja events")
        mem = s["idle"]
        if interactive:
            require(pos(mem["pss_kib"]) and pos(mem["count"]) and mem["count"] <= 2*len(indexes),
                    "resident state")
            current = report["steps"][j]
            event_checks(current,s["ns"],checked,indexes,j==0,d["products"][j])
            if j:
                e = current["events"][0]
                f = d["changes"][j-1]["name"]
                objects = d["products"][j]["objects"]
                require(e["mode"]=="single" and sources.setdefault(f,e["id"])==e["id"]
                        and len(set(sources.values()))==len(sources)
                        and any(k.endswith("/"+f+".o") and v["obj"]==e["object"] for k,v in objects.items()),
                        "edited translation unit")
                require(current["reused"]==int(owners.get(e["slot"])==f),"invalid resident owner")
                owners[e["slot"]] = f
        else:
            require(mem==dict(count=0,pss_kib=0), "compiler still running")


def validate(d, mode, original=None):
    require(d["format"]==1 and d["jobs"]==2 and d["mode"]==mode and d["source"]==prefixes.ARCHIVE_SHA
            and d["scripts"]==trial.signature() and d["launcher"]==CLIENT and sha(d["options"])
            and d["runtime"]=={k:LAB["runtime"][k] for k in ("editor.py","session.py","planner.py")}
            and d["compiler"]==dict(gnu=compiler(PLAIN),exp2=compiler(audit.REF),editor=compiler(LAB["cc1plus"])),
            "compiler or experiment identity")
    require([r["side"] for r in d["runs"]]==[s for order in ORDERS[mode] for s in order],"order")
    edits_match(d,mode,original)
    keys = products(d)
    for row in d["runs"]:
        check_run(row,d,keys)


def metrics(d):
    result = {}
    for side in ORDERS[d["mode"]][0]:
        group = [r for r in d["runs"] if r["side"]==side]
        vals = [trial.totals(r) for r in group]
        pss = [max(t["idle"]["pss_kib"] for t in r["steps"]) for r in group]
        hits = [sum(t["reused"] for t in r.get("report",{}).get("steps",[])[1:]) for r in group]
        result[side] = [*(round(median(u[i] for u in vals)/1e9,3) for i in range(3)),
                        round(median(pss)/1024,1),median(hits)]
    return result


def load(mode, pin):
    raw = gzip.decompress((RESULTS/(mode+".json.gz")).read_bytes())
    require(digest(raw)==pin and not audit.PRIVATE.search(raw), "report identity or private data")
    return json.loads(raw)


def verify(original=None):
    index = json.loads((RESULTS/"identity.json").read_bytes())
    require(set(index)==set(ORDERS)=={p.name[:-8] for p in RESULTS.glob("*.json.gz") if p.name!="pairs.json.gz"},
            "missing report")
    controls = []
    inputs = {}
    for mode, pin in index.items():
        d = load(mode,pin)
        validate(d,mode,original)
        controls.append((d["options"],d["originals"]))
        for e in d["changes"]:
            k = e["name"],e["step"]
            require(inputs.setdefault(k,e["source"])==e["source"],"different change")
        print(mode,metrics(d))
    require(all(c==controls[0] for c in controls),"different options or sources")


if __name__ == "__main__":
    from argparse import ArgumentParser
    p = ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path)
    a = p.parse_args()
    if a.archive:
        with TemporaryDirectory() as tmp:
            src = trial.extract(Path(tmp).resolve(), a.archive)
            verify({n:(src/n).read_bytes() for n in trial.MARKERS})
    else:
        verify()
