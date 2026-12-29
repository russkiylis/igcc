#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure one clean build, then switch between two actual source files twelve times."""
from argparse import ArgumentParser
import gzip
import json
import os
from pathlib import Path
import shlex
import shutil
from statistics import median
from tempfile import TemporaryDirectory

import editor
import timing_focus as f
from timing_focus import CXX, LAUNCH, configure, digest, edits, extract, outputs, prefixes, qml, query, require

HERE=Path(__file__).resolve().parent
OLD=Path("/usr/lib/igcc-lab")
MAIN="main.cpp"
LIBRARY="getoperation.cpp"
# Each version is new. The test changes a command description in main and
# independently changes logging, return behavior and wording in a library.
SEQUENCE=(MAIN,LIBRARY,MAIN,MAIN,LIBRARY,MAIN,LIBRARY,MAIN,MAIN,LIBRARY,MAIN,MAIN)
SIDES=("plain","default","lab2","live")
ORDERS=tuple(tuple(SIDES[(i+j)%4] for i in (0,1,3,2)) for j in range(4))
MODES={"pilot":(("live",),),"checked":(("checked",),),"pair":(("live","default"),),
       "balanced":ORDERS}


def changes(original):
    seq={MAIN:iter(enumerate(f.variants(original[MAIN]))),
         LIBRARY:iter(edits.changes(LIBRARY,original[LIBRARY]).items())}
    result=[]
    for name in SEQUENCE:
        key,data=next(seq[name])
        result.append((name,str(key),data))
    require(len({data for _,_,data in result})==len(result),"repeated source")
    return result


def expected(side,profile,i):
    if side=="lab2":
        return (0 if profile=="debug" else 17 if not i else int(SEQUENCE[i-1]==LIBRARY))
    return int(bool(i)) if i or profile=="debug" else 17


def coverage(report,side,profile):
    require(len(report["steps"])==len(SEQUENCE)+1 and report["jobs"]==2 and report["interactive"]
            and report["check"]==(side=="checked") and report["version"]==
            ("0.5.1~lab2" if side=="lab2" else "0.5.1~lab3"),"session options")
    for i,step in enumerate(report["steps"]):
        n=expected(side,profile,i)
        require(step["served"]==n and step["launched"]==(1 if i else 25) and not step["status"]
                and step["verified"]==(n if side=="checked" else 0) and step["direct"]==step["launched"]-n,
                ("coverage",i,n,step["results"]))
        if i and side!="lab2":
            event,=step["events"]
            mode="single" if profile=="debug" or SEQUENCE[i-1]==MAIN else "nested"
            require(event["mode"]==mode and event["result"]=="shared" and (i<=2 or step["reused"]==1),
                    ("cache miss",i,mode,step["results"]))


def totals(row):
    timings=[step["ns"] for step in row["steps"]]
    return timings[0],sum(timings[1:]),sum(timings)+row["close_ns"]


def summarize(doc):
    for side in MODES[doc["mode"]][0]:
        rows=[t for t in doc["runs"] if t["side"]==side]
        clean,changed,total=[median(v)/1e9 for v in zip(*(totals(x) for x in rows))]
        print(doc["profile"],side,len(rows),f"clean {clean:.3f} edits {changed:.3f} total {total:.3f}",flush=True)


def benchmark(root,args):
    qml.ENV.update(QT_HASH_SEED="0", LC_ALL="C.UTF-8")
    src=extract(root,args.input)
    originals={k:(src/k).read_bytes() for k in (MAIN,LIBRARY)}
    series=changes(originals)
    tools={k:CXX for k in ("default","lab2","live","checked")}
    lib=args.image/"usr/lib/igcc-lab"
    launch=args.image/"usr/bin/igcc-lab-launch"
    require(launch.is_file() and (lib/"entry.py").is_file(),"missing package")
    doc=dict(format=1,jobs=2,source=prefixes.ARCHIVE_SHA,profile=args.profile,mode=args.mode,script=digest(Path(__file__).read_bytes()),
             original={k:digest(v) for k,v in originals.items()},
             edits=[dict(file=k,change=c,source=digest(b)) for k,c,b in series],
             engine=qml.compiler(lib/"cxx"),reference=qml.compiler(CXX),
             client=digest(launch.read_bytes()),old_engine=qml.compiler(OLD/"cxx"),old_client=digest(LAUNCH.read_bytes()),
             runtime={p.name:digest(p.read_bytes()) for p in sorted(lib.glob("*.py"))},
             helpers={k:digest((HERE.parent/k).read_bytes()) for k in ("launch/edits.py","experiments/focus/timing_focus.py",
                     "experiments/nested/sdktool.py","experiments/watch/source_edits.py")},
             products=[],runs=[])
    if args.mode=="balanced":
        tools["plain"]=qml.baseline(root,args.plain)
        doc["plain"]=qml.compiler(tools["plain"])

    def run(side):
        folder=root/"build"
        for name,body in originals.items():
            (src/name).write_bytes(body)
            os.utime(src/name,(edits.EPOCH,edits.EPOCH))
        compiler=tools[side]
        _,_,targets=configure(folder,src,compiler,False)
        debug=args.profile=="debug"
        if debug:
            query(root,"cmake","-S",src,"-B",folder,"-DCMAKE_BUILD_TYPE=Debug",
                  "-DCMAKE_CXX_FLAGS=-O0","-DCMAKE_CXX_FLAGS_DEBUG=-g")
        command=None
        if side in ("lab2","live","checked"):
            tool=LAUNCH if side=="lab2" else launch
            query(root,"cmake","-S",src,"-B",folder,"-DCMAKE_CXX_COMPILER_LAUNCHER="+str(tool))
            if side!="lab2":
                command=["/usr/bin/python3","-IB",lib/"entry.py","edit",folder]
        rows=json.loads((folder/"compile_commands.json").read_text())
        flags={}
        for row in rows:
            driver,*rest=shlex.split(row["command"])
            require(driver==str(compiler) and row["directory"]==str(folder) and "-O0" in rest
                    and [s for s in rest if s.startswith("-g")]==["-g" if debug else "-g0"]
                    and not any(x in row["command"] for x in (".gch","cmake_pch","Unity/")),"compiler or flags")
            flags[row["output"]]=rest
        require(sorted(flags)==targets and len(targets)==len(rows)==25
                and all(not (folder/p).exists() for p in targets),"empty build or input count")
        key=digest(json.dumps(flags,sort_keys=True).replace(str(root),"<ROOT>").encode())
        require(key==doc.setdefault("options",key),"flags changed")
        main_target,=(k for k in targets if k.endswith("/"+MAIN+".o"))
        trial=dict(side=side,steps=[],close_ns=0)
        log=folder/".ninja_log"
        snapshot=log.read_bytes() if log.exists() else b""
        previous=None
        with edits.builder(root,folder,side,trial,interactive_command=command) as step:
            for i,(name,_,body) in enumerate([("","",b""),*series]):
                if i:
                    (src/name).write_bytes(body)
                ns=step()
                updated=log.read_bytes()
                ninja=edits.intervals(edits.recent(snapshot,updated),"sdktool")
                snapshot=updated
                require(ninja["edges"]["compile"]==(1 if i else 25),"wrong number of compilations")
                now=outputs(folder,targets)
                if name==MAIN:
                    f.verify_change(previous,now,main_target)
                elif name==LIBRARY:
                    edits.product_change(previous,now,name)
                if not doc["runs"]:
                    doc["products"].append(now)
                else:
                    ref=doc["products"][i]
                    require(ref==now,("different products",side,i,name,[k for k in ref if ref[k]!=now[k]],
                            [p for p in targets if ref["objects"][p]!=now["objects"][p]]))
                trial["steps"].append(dict(ns=ns,products=edits.fingerprint(now),ninja=ninja))
                previous=now
        if "report" in trial:
            coverage(trial["report"],side,args.profile)
        doc["runs"].append(trial)
        print(side,"clean, edits, total",*(round(x/1e9,3) for x in totals(trial)),flush=True)
        shutil.rmtree(folder)

    for order in MODES[args.mode]:
        for side in order:
            run(side)
    summarize(doc)
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for field in ("input","image","out"):
        cli.add_argument(field,type=Path)
    cli.add_argument("--plain",type=Path)
    cli.add_argument("--profile",choices=("lean","debug"),default="lean")
    cli.add_argument("--mode",choices=MODES,default="pilot")
    args=cli.parse_args()
    args.image=args.image.resolve(strict=True)
    require(not args.out.exists() and (args.mode!="balanced" or args.plain),"output exists or missing baseline")
    with TemporaryDirectory() as tmp:
        data=benchmark(Path(tmp).resolve(),args)
    with args.out.open("xb") as out:
        out.write(gzip.compress((json.dumps(data,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
