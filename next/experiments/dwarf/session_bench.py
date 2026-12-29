#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the DWARF experiment with the unmodified package in the same build directory."""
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

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parents[1]/name) for name in ("editor","launch")]
from image import ENGINE, VERSION, CLIENT, digest, need
from mixed import (CXX, MAIN, LIBRARY, changes, configure, edits, extract, f, outputs,
                   prefixes, qml, query, totals)

# Each pair has a different starting compiler. Full sessions balance
# position and predecessor. Matched runs use just the two controllers.
SIDES=("plain","default","lab3","exp")
ORDERS={
    "pair":[["lab3","exp"]],
    "checked":[["checked"]],
    "matched":[["exp","lab3"],["lab3","exp"],["lab3","exp"],["exp","lab3"]],
    "balanced":[[SIDES[(i+j)%4] for i in (0,1,3,2)] for j in range(4)],
}
FLAGS={"default":["-g"],"four":["-g","-gdwarf-4"],"terse":["-g1"],"five":["-gdwarf-5"],
       "verbose":["-g3"],"none":["-g0"]}


def arch(image):
    lib=image/"usr/lib/igcc-lab"
    launcher=image/"usr/bin/igcc-lab-launch"
    need(digest(launcher.read_bytes())==CLIENT,"launcher")
    return dict(client=CLIENT,version=query(image,"/usr/bin/python3","-IB",lib/"entry.py","--version").strip(),
                runtime={k.name:digest(k.read_bytes()) for k in sorted(lib.glob("*.py"))},
                compiler=qml.compiler(lib/"cxx"))


def scripts():
    base=HERE.parents[1]
    return {k:digest((base/k).read_bytes()) for k in ("experiments/dwarf/session_bench.py",
            "experiments/dwarf/image.py","experiments/focus/timing_focus.py","experiments/nested/sdktool.py",
            "experiments/watch/source_edits.py","editor/mixed.py","launch/edits.py")}


def coverage(trial,profile):
    side=trial["side"]
    if side not in ("lab3","exp","checked"):
        return
    report=trial["report"]
    need(report["version"]==("0.5.1~lab3" if side=="lab3" else VERSION) and
         report["mode"]=="edit" and report["interactive"] and report["jobs"]==2 and
         report["check"]==(side=="checked") and len(report["steps"])==13,"unexpected session")
    grouped=profile=="none" or side!="lab3" and profile!="verbose"
    for i,step in enumerate(report["steps"]):
        total=1 if i else 25
        served=1 if i else 17 if grouped else 0
        need(step["served"]==served and step["verified"]==(served if side=="checked" else 0)
             and step["direct"]==total-served and step["launched"]==total and not step["status"],
             ("unexpected trial",i,step["results"]))
        if i:
            ev,=step["events"]
            file=fname(i)
            mode="nested" if grouped and file==LIBRARY else "single"
            need(ev["result"]=="shared" and ev["mode"]==mode,"wrong edit branch")
            need(step["reused"]==int(i>2 or i==2 and grouped),"unexpected edit setup")


def fname(i):
    from mixed import SEQUENCE
    return SEQUENCE[i-1]


def setup(root,folder,src,driver,image,profile):
    _,_,targets=configure(folder,src,driver,False)
    args=["cmake","-S",src,"-B",folder,"-DCMAKE_BUILD_TYPE=Debug",
          "-DCMAKE_CXX_FLAGS=-O0","-DCMAKE_CXX_FLAGS_DEBUG="+" ".join(FLAGS[profile])]
    if image:
        args.append("-DCMAKE_CXX_COMPILER_LAUNCHER="+str(image/"usr/bin/igcc-lab-launch"))
    query(root,*args)
    rows=json.loads((folder/"compile_commands.json").read_text())
    flags={}
    for row in rows:
        tool,*rest=shlex.split(row["command"])
        need(tool==str(driver) and row["directory"]==str(folder) and "-O0" in rest
             and [s for s in rest if s.startswith("-g")]==FLAGS[profile]
             and not any(x in row["command"] for x in (".gch","cmake_pch","Unity/")),"compiler or flags")
        flags[row["output"]]=rest
    need(sorted(flags)==targets and len(targets)==len(rows)==25 and
         all(not (folder/p).exists() for p in targets),"empty build")
    return targets,digest(json.dumps(flags,sort_keys=True).replace(str(root),"<ROOT>").encode())


def bench(root,o):
    qml.ENV.update(QT_HASH_SEED="0",LC_ALL="C.UTF-8")
    src=extract(root,o.input)
    originals={k:(src/k).read_bytes() for k in (MAIN,LIBRARY)}
    series=changes(originals)
    control=arch(o.base)
    candidate=arch(o.image)
    need(control["version"]=="igcc-lab 0.5.1~lab3" and control["compiler"]["cc1plus"]==ENGINE and
         candidate["version"]=="igcc-lab "+VERSION,"unexpected image")
    doc=dict(format=1,jobs=2,profile=o.profile,mode=o.mode,source=prefixes.ARCHIVE_SHA,
             reference=qml.compiler(CXX),lab3=control,exp=candidate,scripts=scripts(),
             original={k:digest(v) for k,v in originals.items()},flags=FLAGS[o.profile],
             edits=[dict(file=k,change=c,source=digest(b)) for k,c,b in series],products=[],runs=[])
    plain=None
    if o.mode=="balanced":
        plain=qml.baseline(root,o.plain)
        doc["plain"]=qml.compiler(plain)
    for order in ORDERS[o.mode]:
        for side in order:
            folder=root/"build"
            for name,body in originals.items():
                (src/name).write_bytes(body)
                os.utime(src/name,(edits.EPOCH,edits.EPOCH))
            image={"lab3":o.base,"exp":o.image,"checked":o.image}.get(side)
            targets,key=setup(root,folder,src,plain if side=="plain" else CXX,image,o.profile)
            need(doc.setdefault("options",key)==key,"changed command")
            target,=(i for i in targets if i.endswith("/"+MAIN+".o"))
            cmd=["/usr/bin/python3","-IB",image/"usr/lib/igcc-lab/entry.py","edit",folder] if image else None
            run=dict(side=side,steps=[],close_ns=0)
            log=folder/".ninja_log"
            snapshot=log.read_bytes() if log.exists() else b""
            prev=None
            with edits.builder(root,folder,side,run,interactive_command=cmd) as step:
                for i,(filename,_,body) in enumerate([("","",b""),*series]):
                    if i:
                        (src/filename).write_bytes(body)
                    elapsed=step()
                    after=log.read_bytes()
                    ninja=edits.intervals(edits.recent(snapshot,after),"sdktool")
                    snapshot=after
                    need(ninja["edges"]["compile"]==(1 if i else 25),"wrong object count")
                    now=outputs(folder,targets)
                    if filename==MAIN:
                        f.verify_change(prev,now,target)
                    elif filename==LIBRARY:
                        edits.product_change(prev,now,filename)
                    if not doc["runs"]:
                        doc["products"].append(now)
                    ref=doc["products"][i]
                    need(ref==now,("product mismatch",side,i,[k for k in ref if ref[k]!=now[k]],
                         [p for p in targets if ref["objects"][p]!=now["objects"][p]]))
                    run["steps"].append(dict(ns=elapsed,products=edits.fingerprint(now),ninja=ninja))
                    prev=now
            coverage(run,o.profile)
            doc["runs"].append(run)
            print(side,o.profile,"clean, edits, total",*(round(x/1e9,4) for x in totals(run)),flush=True)
            shutil.rmtree(folder)
    for side in ORDERS[o.mode][0]:
        values=[totals(r) for r in doc["runs"] if r["side"]==side]
        print(side,len(values),*[round(median(x)/1e9,4) for x in zip(*values)],flush=True)
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for a in ("input","base","image","out"):
        cli.add_argument(a,type=Path)
    cli.add_argument("--mode",choices=ORDERS,default="pair")
    cli.add_argument("--plain",type=Path)
    cli.add_argument("--profile",choices=FLAGS,default="default")
    opts=cli.parse_args()
    need(not opts.out.exists() and (opts.mode!="balanced" or opts.plain),"old output or missing control")
    opts.base=opts.base.resolve(strict=True)
    opts.image=opts.image.resolve(strict=True)
    with TemporaryDirectory() as tmp:
        data=bench(Path(tmp).resolve(),opts)
    with opts.out.open("xb") as out:
        out.write(gzip.compress((json.dumps(data,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
