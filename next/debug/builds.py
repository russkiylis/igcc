#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fresh builds, real edits and final links for the Debug session package."""
from argparse import ArgumentParser
import gzip
import json
import os
from pathlib import Path
import shlex
import shutil
from statistics import median
import sys
from tempfile import TemporaryDirectory

from stage import HERE, NEXT, VERSION, need
sys.path.insert(0,str(NEXT/"experiments/dwarf"))
import session_bench as b
from session_bench import (MAIN, LIBRARY, CXX, digest, query, edits, qml, totals, arch)

SIDES=("plain","default","lab3","live")
ORDERS={
    "pilot":(("live",),),
    "checked":(("checked",),),
    "pair":(("serial","live"),),
    "balanced":tuple(tuple(SIDES[(i+j)%4] for i in (0,1,3,2)) for j in range(4)),
    "dual":(("serial","live"),("live","serial"),("live","serial"),("serial","live")),
    "quick":(("plain","default","live"),("default","live","plain"),("live","plain","default")),
}
OLD="0.5.1~lab3"
PROFILES={"debug":"-g","lean":"-g0"}
SCRIPTS=("debug/builds.py","debug/stage.py","experiments/qml/app.py","experiments/qml/prepare.py",
         "experiments/qml/inputs.py","experiments/qml/CMakeLists.txt","experiments/qml/probe.cpp")


def scripts():
    return {**b.scripts(),**{p:digest((NEXT/p).read_bytes()) for p in SCRIPTS}}


def verify_report(row,proj,profile):
    side=row["side"]
    if side in ("default","plain"):
        need("report" not in row,"wrong driver")
        return
    doc=row["report"]
    checked=side=="checked"
    fast=side in ("live","checked")
    old=side=="lab3"
    sdk=proj=="sdktool"
    grouped=not old or profile=="lean"
    need(doc["version"]==(OLD if old else VERSION) and doc["jobs"]==2 and
         doc["mode"]=="edit" and doc["interactive"] and doc["check"]==checked and
         doc.get("overlap",False)==fast and len(doc["steps"])==(13 if sdk else 9),"version or options")
    for i,v in enumerate(doc["steps"]):
        if sdk:
            shared=(1 if i else (17 if grouped else 0))
            need(v["launched"]==(1 if i else 25),"number of C++ commands")
        else:
            shared=(1 if i else 64) if grouped else 0
            need(v["launched"]==row["steps"][i]["ninja"]["edges"]["compile"],"QML commands")
        need(not v["status"] and v["served"]==shared and v["verified"]==shared*checked
             and v["served"]+v["direct"]==v["launched"],("session coverage",side,i,shared,v["results"]))
        active=[e for e in v["events"] if e.get("overlap")]
        need(len(active)==int(fast and sdk and i>0),("unexpected overlap",side,i))
        if active:
            ev,=active
            need(0<ev["bytes"]<=192*1024*1024 and 0<=ev["early_bytes"]<=ev["bytes"]
                 and ev["result"]=="shared" and ev["compare_ns"]>0,"stream counters")
        if sdk and i:
            ev,=v["events"]
            need(ev["mode"]==("nested" if grouped and b.fname(i)==LIBRARY else "single")
                 and v["reused"]==int(i>2 or i==2 and grouped),"wrong selection")
        if not sdk and shared:
            need(v["reused"]==(1 if i else 62) and all(ev["mode"]=="qml" for ev in v["events"] if ev["result"]=="shared"),
                 "wrong QML state")


def prepare(root,o):
    if o.project=="sdktool":
        src=b.extract(root,o.sources)
        original={n:(src/n).read_bytes() for n in (MAIN,LIBRARY)}
        return src,None,original,b.changes(original),b.prefixes.ARCHIVE_SHA
    src,names=qml.fixture(root,o.sources,64)
    original={n:(src/n).read_bytes() for n in edits.CONTROLS}
    seq=[(n,k,data) for n,raw in original.items() for k,data in edits.changes(n,raw).items()]
    return src,names,original,seq,edits.PIN


def configure(root,src,folder,tool,image,names,profile):
    if names:
        _,owners,targets,_=qml.configure(folder,src,tool,names,False,"-O0")
    else:
        _,_,targets=b.configure(folder,src,tool,False)
        owners=None
    args=["cmake","-S",src,"-B",folder]
    if profile=="debug":
        args+=["-DCMAKE_BUILD_TYPE=Debug","-DCMAKE_CXX_FLAGS=-O0","-DCMAKE_CXX_FLAGS_DEBUG=-g"]
    if image:
        args.append("-DCMAKE_CXX_COMPILER_LAUNCHER="+str(image/"usr/bin/igcc-lab-launch"))
    if len(args)>5:
        query(root,*args)
    rows=json.loads((folder/"compile_commands.json").read_bytes())
    flags={}
    for row in rows:
        driver,*rest=shlex.split(row["command"])
        need(driver==str(tool) and row["directory"]==str(folder) and "-O0" in rest
             and [a for a in rest if a.startswith("-g")]==[PROFILES[profile]]
             and not any(s in row["command"] for s in (".gch","cmake_pch","Unity/")),"flags")
        flags[row["output"]]=rest
    need(sorted(flags)==targets and len(targets)==len(rows)==(70 if names else 25) and
         all(not (folder/n).exists() for n in targets),"dirty build")
    return owners,targets,digest(json.dumps(flags,sort_keys=True).replace(str(root),"<ROOT>").encode())


def one(root,src,plan,names,o,doc,side,tool):
    folder=root/"build"
    image=None if side in ("plain","default") else o.previous if side=="lab3" else o.image
    owners,targets,options=configure(root,src,folder,tool,image,names,o.profile)
    need(options==doc.setdefault("options",options),"unequal options")
    cmd=None
    if image:
        cmd=["/usr/bin/python3","-IB",image/"usr/lib/igcc-lab/entry.py","edit",folder]
        if side in ("live","checked"):
            cmd.append("--overlap")
    if not names:
        target,=(n for n in targets if n.endswith("/"+MAIN+".o"))
    run=dict(side=side,steps=[],close_ns=0)
    log=folder/".ninja_log"
    before=log.read_bytes() if log.exists() else b""
    prev=None
    with edits.builder(root,folder,side,run,interactive_command=cmd) as step:
        for i,(filename,_,body) in enumerate([("","",b""),*plan]):
            if i:
                (src/filename).write_bytes(body)
            elapsed=step()
            after=log.read_bytes()
            ninja=edits.intervals(edits.recent(before,after),"probe" if names else "sdktool")
            before=after
            if names:
                now=edits.inspect_qml(folder,src,names,owners,targets)
                if i:
                    delta=edits.product_change(prev,now,filename)
                    need(len(delta)<=ninja["edges"]["compile"] and
                         doc["edits"][i-1].setdefault("changed",delta)==delta,"QML change")
            else:
                now=b.outputs(folder,targets)
                if filename==MAIN:
                    b.f.verify_change(prev,now,target)
                elif filename==LIBRARY:
                    edits.product_change(prev,now,filename)
            if not doc["runs"]:
                doc["products"].append(now)
            ref=doc["products"][i]
            need(ref==now,("product mismatch",side,i,[k for k in ref if ref[k]!=now[k]],
                          [p for p in targets if ref["objects"][p]!=now["objects"][p]]))
            run["steps"].append(dict(ns=elapsed,products=edits.fingerprint(now),ninja=ninja))
            prev=now
    verify_report(run,o.project,o.profile)
    doc["runs"].append(run)
    print(side,o.project,o.profile,"clean, edits, total",*(round(x/1e9,4) for x in totals(run)),flush=True)
    shutil.rmtree(folder)


def bench(root,o):
    qml.ENV.update(QT_HASH_SEED="0",LC_ALL="C.UTF-8")
    src,names,raw,seq,pin=prepare(root,o)
    sides=ORDERS[o.mode][0]
    doc=dict(format=1,project=o.project,jobs=2,profile=o.profile,source=pin,mode=o.mode,
             image=arch(o.image),scripts=scripts(),reference=qml.compiler(CXX),runs=[],products=[],
             original={k:digest(v) for k,v in raw.items()},
             edits=[dict(file=k,change=c,source=digest(v)) for k,c,v in seq])
    need(doc["image"]["version"]=="igcc-lab "+VERSION,"wrong trial version")
    if "lab3" in sides:
        doc["lab3"]=arch(o.previous)
        need(doc["lab3"]["version"]=="igcc-lab "+OLD,"wrong comparator")
    if "plain" in sides:
        plain=qml.baseline(root,o.plain)
        doc["plain"]=qml.compiler(plain)
    for order in ORDERS[o.mode]:
        for side in order:
            for name,text in raw.items():
                (src/name).write_bytes(text)
                os.utime(src/name,(edits.EPOCH,edits.EPOCH))
            one(root,src,seq,names,o,doc,side,plain if side=="plain" else CXX)
    for side in sides:
        cols=zip(*(totals(r) for r in doc["runs"] if r["side"]==side))
        print(side,"median",*(round(median(g)/1e9,4) for g in cols),flush=True)
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("project",choices=("sdktool","controls"))
    cli.add_argument("profile",choices=PROFILES)
    for key in ("sources","image","out"):
        cli.add_argument(key,type=Path)
    cli.add_argument("--mode",choices=ORDERS,default="pilot")
    cli.add_argument("--plain",type=Path)
    cli.add_argument("--previous",type=Path)
    opts=cli.parse_args()
    need(not opts.out.exists(),"existing report")
    for key in ("sources","image","plain","previous"):
        if getattr(opts,key):
            setattr(opts,key,getattr(opts,key).resolve(strict=True))
    with TemporaryDirectory() as tmp:
        doc=bench(Path(tmp).resolve(),opts)
    with opts.out.open("xb") as f:
        f.write(gzip.compress((json.dumps(doc,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
