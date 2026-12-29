#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the lab3 release record, sessions, programs, timings and launcher decisions offline."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
import re
from statistics import median
import sys

from layout import LAUNCH, HERE, VERSION, entry, focus, session
import artifacts
import mixed
import tasks
from mixed import edits, digest, prefixes, require

sys.path.insert(0,str(LAUNCH))
import audit
import languages
import test_clock
import dialects_edit
from audit import sha, pos, compiler

RESULTS=HERE/"results"
EX=HERE.parent/"experiments"
BASE=json.loads((LAUNCH/"results/identity.json").read_text())
LAYOUT=json.loads((EX/"layout/results/identity.json").read_text())
PROFILE={"lean":"timing","debug":"debug-timing"}
RECORDS={"smoke","dialects","dialects-edit","clock","lean","debug","tasks","controls",
         "lean-check","debug-check","tasks-check","controls-check","rebuild"}


def read(path):
    data=gzip.decompress(path.read_bytes())
    require(not audit.PRIVATE.search(data) and b"test-edit-error" not in data, "private report")
    return json.loads(data)


def reference(name):
    return read(EX/("focus/results/"+name+".json.gz"))


def identity(info):
    require(info["format"]==1 and info["version"]==VERSION and
            info["cc1plus"]==LAYOUT["cc1plus"] and info["before_bolt"]==LAYOUT["before"] and
            info["editor_fdata"]==LAYOUT["profile"] and info["units"]==LAYOUT["units"] and
            info["reference"]==audit.REF and
            all(info[k]==BASE[k] for k in ("client","profdata","fdata")), "lab3 engine")
    require(info["inputs"]=={p.name:digest(p.read_bytes()) for p in HERE.iterdir()
            if p.is_file() and p.suffix in ("",".py",".mk")} and
            info["plan"]==digest((RESULTS/"plan.json").read_bytes()) and
            info["readme"]==digest((HERE/"README.md").read_bytes()),"experiment files")
    require(set(info["assets"])=={artifacts.PUBLIC+k for k in (".deb","_source.tar.xz")}
            and all(map(sha,info["assets"].values())),"binary and source")
    require(set(info["reports"])=={p.name[:-8] for p in RESULTS.glob("*.json.gz")}==RECORDS,"report list")


def load(key,info):
    path=RESULTS/(key+".json.gz")
    require(info["reports"][key]==digest(gzip.decompress(path.read_bytes())),"changed result")
    doc=read(path)
    require(doc["format"]==1,"report version")
    if key not in ("clock","smoke","rebuild"):
        require(doc["engine"]==compiler(info["cc1plus"]) and doc["client"]==info["client"]
                and doc["reference"]==compiler(audit.REF),"wrong benchmark package")
    return doc


def runtime():
    files = {Path(k).name:digest(v.read_bytes()) for k,v in artifacts.FILES.items()
             if k.startswith(artifacts.LIB) and k.endswith(".py")}
    return dict(files,**{k+".py":digest(f().encode()) for k,f in
                         (("entry",entry),("focus",focus),("session",session))})


def smoke(doc,info):
    require(doc["cc1plus"]==info["cc1plus"] and doc["launcher"]==info["client"]
            and doc["script"]==digest((HERE/"smoke.py").read_bytes()),"smoke inputs")
    require([(d["jobs"],d["check"]) for d in doc["sessions"]]==
            [(n,c) for n in (1,2) for c in (False,True)],"smoke sessions")
    for trial in doc["sessions"]:
        n,check=trial["jobs"],trial["check"]
        records=trial["steps"]
        answers=[14,15,17,20,50,51,52,None,53,54,55,55,55]
        if n==2:
            answers=[a+3 if a is not None and i>=3 else a for i,a in enumerate(answers)]
        require([r["answer"] for r in records]==answers,"application result")
        require(set(trial["products"])=={"main.cpp.o","extra.cpp.o","one.cpp.o","two.cpp.o","three.cpp.o","exe"}
                and all(map(sha,trial["products"].values())),"clean comparison")
        for i,r in enumerate(records):
            row=r["step"]
            expected={0:{"shared":3,"initial build":2},3:{"shared":n},4:{"changed search":1},
                      7:{"diagnostic":1},11:{},12:{"setup refused":1}}.get(i,{"shared":1})
            require(row["results"]==expected==dict(Counter(e["result"] for e in row["events"]))
                    and row["served"]==expected.get("shared",0) and row["launched"]==sum(expected.values())
                    and row["served"]+row["direct"]==row["launched"] and row["verified"]==row["served"]*check
                    and (row["status"]!=0)==(i==7) and row["reused_plan"]==(i not in (0,9))
                    and 0<row["plan_ns"]<=row["ns"], "smoke decisions")
            if i==7:
                err,=row["events"]
                require(err["status"]==1 and sha(err["diagnostic_sha256"])
                        and pos(err["diagnostic_bytes"]),"missing local diagnostic metadata")
    print("4 edit sessions, 52 steps, symlink switch, error, repair, reset, clean comparison")


def clock_and_dialects(clock,lang):
    require(lang["report"]["version"]==VERSION and
            all(t["report"]["version"]==VERSION for t in clock["series"]),"wrong language test package")
    test_clock.check(clock)
    languages.check(lang)


def events(s,checked,product,wall,initial):
    require(0<s["plan_ns"]<=s["ns"]<=wall and s["status"]==0 and s["reused_plan"] is not initial
            and s["direct"]+s["served"]==s["launched"] and s["verified"]==s["served"]*checked
            and len(s["events"])<=s["launched"], "interactive counters")
    calls=s["events"]
    require(len({e["id"] for e in calls})==len(calls) and
            all(re.fullmatch("[0-9a-f]{16}",e["id"]) for e in calls) and
            dict(Counter(e["result"] for e in calls))==s["results"] and
            set(s["results"])<={"shared","initial build"}, "unexpected launcher path")
    served=[e for e in calls if e["result"]=="shared"]
    require(len(served)==s["served"] and s["reused"]==sum("setup_ns" not in e for e in served),
            "parser count")
    valid=Counter(v["obj"] for v in product["objects"].values())
    for e in served:
        require(e["slot"] in (0,1) and e["frontend_ns"]+e["assemble_ns"]==e["trial_ns"] and
                pos(e["frontend_ns"]) and pos(e["assemble_ns"]) and
                e["trial_ns"]+e.get("check_ns",0)+e.get("setup_ns",0)<=e["ns"]<=s["ns"]
                and ("check_ns" in e) is checked and (not checked or pos(e["check_ns"])),"trial timing")
        if "setup_ns" in e:
            require(all(pos(e[k]) for k in ("tokens","rss_kib","setup_ns")) and
                    pos(e["search"]["hits"]),"expected parser setup")
        if checked or e["mode"]=="single":
            valid[e["object"]]-=1
            require(valid[e["object"]]>=0,"unexpected object")


def verify_trials(doc,checked,project,orders,count):
    sequence=[side for group in orders for side in group]
    require(doc["jobs"]==2 and doc["mode"]==("checked" if checked else "balanced")
            and [r["side"] for r in doc["runs"]]==sequence and
            (checked or doc["plain"]==compiler(audit.PLAIN)),"control or order")
    apps=doc["products"]
    hashes=[edits.fingerprint(a) for a in apps]
    require(len(apps)==1+len(doc["edits"])==len({p["binary"] for p in apps}),"missing executable")
    for trial in doc["runs"]:
        rows=trial["steps"]
        side=trial["side"]
        require([t["products"] for t in rows]==hashes,"different compiled program")
        for i,row in enumerate(rows):
            ninja=row["ninja"]
            edges,ms=ninja["edges"],ninja["ms"]
            require(pos(row["ns"]) and edges["link"]==1 and all(map(pos,edges.values()))
                    and set(ms)<={"compile","link","archive","other","gap","overlap"}
                    and all(map(pos,ms.values())) and 0<sum(ms.values())*1000000<=row["ns"]+2000000,
                    "Ninja clock")
            expected=1 if i else count
            if i and project=="controls":
                expected=len(doc["edits"][i-1]["changed"])
            require(edges["compile"]==expected and
                    (project!="tasks" or pos(edges["other"])),"Ninja build")
        if side in ("plain","default"):
            require("report" not in trial and trial["close_ns"]==0,"unexpected parser")
            continue
        r=trial["report"]
        edit=project!="controls" and side!="lab2"
        require(r["format"]==1 and r["version"]==(BASE["version"] if side=="lab2" else VERSION)
                and r["check"] is checked and r["interactive"] and r["minimum"]==3 and r["jobs"]==2 and
                r.get("mode")==("edit" if edit else None) and len(r["steps"])==len(rows) and
                0<r["close_ns"]<=trial["close_ns"],"wrong session")
        if project=="sdktool":
            mixed.coverage(r,side,doc["profile"])
        for i,s in enumerate(r["steps"]):
            events(s,checked,apps[i],rows[i]["ns"],i==0)
            if project=="tasks":
                require(s["served"]==int(i>0) and s["reused"]==int(i>1) and s["candidates"]==1 and
                        s["launched"]==(1 if i else 2) and s["groups"]==1 and
                        all(e["mode"]=="single" for e in s["events"]),"QtConcurrent coverage")
            elif project=="controls":
                require(s["served"]==(1 if i else 64) and s["reused"]==(1 if i else 62)
                        and s["groups"]==1 and s["candidates"]==64 and
                        all(e["mode"]=="qml" for e in s["events"]),"QML coverage")
            else:
                debug=doc["profile"]=="debug"
                groups,candidates=(((0,0) if debug else (1,17)) if side=="lab2" else
                                   ((23,23) if debug else (7,23)))
                require((s["groups"],s["candidates"])==(groups,candidates),"sdktool plan")


def sdk(doc,profile,checked):
    base=reference(PROFILE[profile])
    library=read(EX/"watch/results/app.json.gz")["sources"][mixed.LIBRARY]
    require(doc["source"]==prefixes.ARCHIVE_SHA and doc["profile"]==profile and
            doc["original"]=={mixed.MAIN:base["original"],mixed.LIBRARY:library["source"]} and
            doc["options"]==base["flags"],"sdktool inputs")
    sequence=iter(enumerate(base["edits"]))
    library_changes=iter(("wording","logging","status","amend"))
    edits_expected=[]
    for file in mixed.SEQUENCE:
        if file==mixed.MAIN:
            change,source=next(sequence)
        else:
            change=next(library_changes)
            source=library["edits"][change]
        edits_expected.append(dict(change=str(change),file=file,source=source))
    require(doc["edits"]==edits_expected and len({e["source"] for e in edits_expected})==12,
            "unexpected C++ changes")
    inputs=("launch/edits.py","experiments/focus/timing_focus.py",
            "experiments/nested/sdktool.py","experiments/watch/source_edits.py")
    require(doc["script"]==digest((HERE/"mixed.py").read_bytes())
            and doc["helpers"]=={k:digest((HERE.parent/k).read_bytes()) for k in inputs}
            and doc["old_client"]==BASE["client"] and doc["old_engine"]==compiler(BASE["cc1plus"])
            and doc["runtime"]==runtime(),"sdktool harness")
    previous=None
    for i,app in enumerate(doc["products"]):
        audit.product(app,"sdktool")
        if i:
            file=edits_expected[i-1]["file"]
            if file==mixed.MAIN:
                mixed.f.verify_change(previous,app,base["target"])
            else:
                edits.product_change(previous,app,file)
        previous=app
    verify_trials(doc,checked,"sdktool",mixed.MODES[doc["mode"]],25)


def concurrent(doc,checked):
    previous=reference("tasks")
    q=tasks.q
    require(doc["source"]==q.PIN and doc["edits"]==previous["edits"] and
            doc["options"]==previous["options"] and doc["scripts"]==tasks.scripts(),
            "QtConcurrent inputs")
    tests=0
    for i,app in enumerate(doc["products"]):
        require(app["tests"]==q.expected(i==6) and all(sha(app[k]) for k in ("binary","moc","sections")),
                "QtTest coverage")
        tests+=sum(app["tests"].values())
        objects=app["objects"]
        require(len(objects)==2 and any(k.endswith("/mocs_compilation.cpp.o") for k in objects)
                and any(k.endswith("/"+q.SOURCE+".o") for k in objects)
                and all(sha(r["obj"]) and sha(r["deps"]) and pos(r["count"]) for r in objects.values()),
                "AUTOMOC or main object")
        if i:
            q.delta(doc["products"][i-1],app,i==6)
    verify_trials(doc,checked,"tasks",tasks.ORDERS[doc["mode"]],2)
    return tests*len(doc["runs"])


def controls(doc,checked):
    base=read(LAUNCH/"results/edits-controls.json.gz")
    require(doc["project"]=="controls" and doc["source"]==audit.PIN and doc["opt"]==0
            and doc["options"]==base["options"] and doc["edits"]==base["edits"]
            and doc["harness"]==digest((LAUNCH/"edits.py").read_bytes()),"Qt Quick inputs")
    audit.edit_plan(doc)
    verify_trials(doc,checked,"controls",[["checked"]] if checked else edits.ORDERS,70)


def summarize(doc):
    for side in dict.fromkeys(t["side"] for t in doc["runs"]):
        runs = [r for r in doc["runs"] if r["side"]==side]
        cold,changed,total=[median(v)/1e9 for v in zip(*(mixed.totals(t) for t in runs))]
        yield side,len(runs),cold,changed,total


def pair(data,key):
    trial,control=data[key],data[key+"-check"]
    require(all(trial[k]==control[k] for k in ("client","engine","options","edits","source","reference")),
            "verification workload changed")
    tests=0
    for checked,doc in enumerate((trial,control)):
        if key in PROFILE:
            sdk(doc,key,bool(checked))
        elif key=="tasks":
            tests+=concurrent(doc,bool(checked))
        else:
            require(key=="controls","unknown project")
            controls(doc,bool(checked))
    checked_steps=control["runs"][0]["report"]["steps"]
    num=sum(s["verified"] for s in checked_steps)
    require(num=={"lean":29,"debug":12,"tasks":6,"controls":72}[key],"checked count")
    for side,n,cold,edits_s,total in summarize(trial):
        print(f"{key:8} {side:<8} {n} runs   {cold:.3f} s clean   {edits_s:.3f} s edits   {total:.3f} s combined")
    print(num,"compared objects",f"and {tests} QtTest passes" if tests else "")
    return tests


def rebuild(d,info):
    original,other=d["original"],d["rebuilt"]
    require(d["source"]==info["assets"][artifacts.PUBLIC+"_source.tar.xz"] and
            d["script"]==digest((HERE/"rebuilt.py").read_bytes()) and
            original["deb"]==info["assets"][artifacts.PUBLIC+".deb"] and
            original["cc1plus"]==info["cc1plus"] and
            original["text"]=="3337ee335bdab5d129bc8200e97d63e17e951a6b09fdd96e8a1eb391634d7241" and
            original["client"]==other["client"]==info["client"] and
            original["files"]==other["files"]==25 and
            d["profile"]==info["editor_fdata"] and d["profdata"]==info["profdata"] and
            d["units"]==info["units"] and len(d["units"])==7 and
            all(sha(other[k]) for k in ("cc1plus","text","deb")) and sha(d["before_bolt"]),
            "rebuild inputs")
    same=original["cc1plus"]==other["cc1plus"]
    changed=[] if same else [artifacts.LIB+"cc1plus", artifacts.DOC+"build-info"]
    require(d["changed"]==changed and (same or original["deb"]!=other["deb"])
            and (not same or original["text"]==other["text"]),"changed package contents")
    audit.demo(d["demo"],other["cc1plus"],version=VERSION)
    smoke(d["smoke"],other)
    for k in ("dialects","dialects-edit"):
        require(d[k]["engine"]==compiler(other["cc1plus"]) and d[k]["client"]==other["client"]
                and d[k]["reference"]==compiler(info["reference"]),"wrong rebuild test")
    clock_and_dialects(d["clock"],d["dialects"])
    dialects_edit.check(d["dialects-edit"])
    print("same 7 source units, client and profiles, identical compiler:",same,
          "text:",original["text"]==other["text"],"deb:",original["deb"]==other["deb"])


def verify():
    info=json.loads((RESULTS/"identity.json").read_text())
    identity(info)
    data={k:load(k,info) for k in RECORDS}
    smoke(data["smoke"],info)
    clock_and_dialects(data["clock"],data["dialects"])
    dialects_edit.check(data["dialects-edit"])
    rebuild(data["rebuild"],info)
    count=sum(pair(data,k) for k in (*PROFILE,"tasks","controls"))
    require(count==920,"QtTest total")
    return data


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--assets",type=Path)
    o=cli.parse_args()
    verify()
    if o.assets:
        artifacts.verify_assets(o.assets)
