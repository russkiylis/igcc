#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Four matched CMake builds of a static Qt Quick Templates subset and real body edits."""
from argparse import ArgumentParser,Namespace
import json
from pathlib import Path
import re
import shlex
import shutil
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory

from stage_qt import HERE,NEXT,LIB,LAUNCH,sha,stage,build
sys.path.insert(0,str(HERE.parent/"guarded"))
import time_qt as base
from time_qt import REFERENCE,qt
from common import digest,require,compiler,save
import edits

SIDES=("plain","default","lab4","trial")
ORDERS={
    "pilot":[("trial",)],
    "checked":[("checked",)],
    "balanced":[tuple(SIDES[(i+j)%4] for j in (0,1,3,2)) for i in range(4)],
}
BUSY="qquickbusyindicator.cpp"
PROGRESS="qquickprogressbar.cpp"
EDITS=(
    (BUSY,b"bool running = true;",b"bool running = false;"),
    (BUSY,b"return d->running;",b"return !d->running;"),
    (PROGRESS,b"qreal to = 1;",b"qreal to = 100;"),
    (PROGRESS,b"qreal to = 100;",b"qreal to = 50;"),
    (BUSY,b"bool running = false;",b"bool running = true;"),
    (PROGRESS,b"return 1.0 - position();",b"return 0.75 - position();"),
)
ARCHIVE="libcontrols.a"
FILES=("bench_guards.py","stage_qt.py","route.py","../guarded/time_qt.py","../guarded/qt_inputs.py",
       "../guarded/common.py","../guarded/prepare.py","../guarded/cpp.mk","../guarded/guarded.mk",
       "../dwarf/dwarf.mk","build","rebase.py","../search/history.py","../search/directory.inc",
       "../search/resolved.inc","../layout/optimize","../../debug/stage.py","../../launch/edits.py")


def scripts():
    return {k:sha(HERE/k) for k in FILES}


def sequence(src):
    orig={k:(src/k).read_bytes() for k in (BUSY,PROGRESS)}
    value=orig.copy()
    changes=[]
    for filename,before,after in EDITS:
        data=value[filename]
        require(data.count(before)==1,"unexpected Qt source "+filename)
        value[filename]=data.replace(before,after)
        changes.append((filename,value[filename]))
    return orig,changes


def configure(root,src,folder,tool,flags,image):
    require(not folder.exists() and all(re.fullmatch(r"[-+A-Za-z0-9._/=]+",x) for x in flags),"flags")
    cli=["cmake","-S",src,"-B",folder,"-G","Ninja","-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
         "-DCMAKE_CXX_COMPILER="+str(tool),"-DCMAKE_CXX_FLAGS="+" ".join(flags)]
    if image:
        cli.append("-DCMAKE_CXX_COMPILER_LAUNCHER="+str(image/LAUNCH))
    r=subprocess.run(cli,env=edits.qml.ENV,cwd=root,capture_output=True,timeout=60)
    require(not r.returncode,("configuration",r.stderr[-500:]))
    rows=json.loads((folder/"compile_commands.json").read_bytes())
    targets={}
    for row in rows:
        path=Path(row["file"])
        target=row["output"]
        args=shlex.split(row["command"])
        require(args==[str(tool),*flags,"-o",target,"-c",str(path)] and path.parent==src and
                row["directory"]==str(folder) and target=="CMakeFiles/controls.dir/"+path.name+".o" and
                not (folder/target).exists(),("unmatched compiler command",args[-6:]))
        targets[path.name]=target
    require(len(rows)==len(targets)==12 and set(targets)==qt.CPP and not (folder/ARCHIVE).exists(),
            "unexpected targets")
    return targets


def snapshot(folder,targets):
    return {**{k:sha(folder/p) for k,p in targets.items()},ARCHIVE:sha(folder/ARCHIVE)}


def run_one(root,flags,tool,image,side,doc,original,updates):
    src,folder=root/"inputs",root/"build"
    for k,raw in original.items():
        (src/k).write_bytes(raw)
    targets=configure(root,src,folder,tool,flags,image)
    cmd=None
    if image:
        cmd=["/usr/bin/python3","-IB",image/LIB/"entry.py","edit",folder,"--overlap"]
    run=dict(side=side,close_ns=0,steps=[])
    log=folder/".ninja_log"
    seen=b""
    with edits.builder(root,folder,side,run,interactive_command=cmd) as step:
        for i,(filename,srcbytes) in enumerate([("",b""),*updates]):
            if i:
                (src/filename).write_bytes(srcbytes)
            wall=step()
            after=log.read_bytes()
            lines=edits.recent(seen,after)
            events=[row.split(b"\t") for row in lines.splitlines() if not row.startswith(b"#")]
            names=[e[3].decode() for e in events]
            expected=[targets[filename]] if i else list(targets.values())
            require(sorted(names)==sorted([ARCHIVE,*expected]),("edges",names))
            data=snapshot(folder,targets)
            if i:
                changed={k for k in data if data[k]!=last[k]}
                require(changed=={ARCHIVE,filename},("incorrect edit",i,changed))
            if not doc["runs"]:
                doc["products"].append(data)
            baseline=doc["products"][i]
            require(data==baseline,("changed outputs",side,i,[k for k in data if baseline.get(k)!=data[k]]))
            last=data
            seen=after
            times={e[3].decode():int(e[1])-int(e[0]) for e in events}
            run["steps"].append(dict(wall=wall,archive_ms=times[ARCHIVE],
                                     compile_ms=[times[k] for k in expected]))
    if image:
        steps=run["report"]["steps"]
        print("session",*(f"{s['served']}/{s['launched']}" for s in steps),flush=True)
        for st in steps:
            if st["direct"] and side!="lab4":
                print(st["results"],flush=True)
        require(not any(s["results"].get("mismatch") or s["status"] for s in steps),"session failure")
    print(side,*(f"{d/1e9:.3f}" for d in totals(run)),flush=True)
    doc["runs"].append(run)
    shutil.rmtree(folder)


def totals(run):
    t=[s["wall"] for s in run["steps"]]
    return t[0],sum(t[1:]),sum(t)+run["close_ns"]


def show(runs):
    for key in dict.fromkeys(r["side"] for r in runs):
        items=[totals(r) for r in runs if r["side"]==key]
        print(key,*(f"{median(a)/1e9:.4f}" for a in zip(*items,strict=True)))


def before_layout(tool):
    manifest=(tool.parent/"tuned.sha256").read_text().splitlines()
    require(len(manifest)==3,"expected three BOLT inputs/outputs")
    original,data,output=[line.split("  ",1) for line in manifest]
    base=Path(original[1]).parent
    require(original[0]==sha(base/"cc1plus") and data[0]==sha(Path(data[1])) and
            output==[sha(tool),"cc1plus"],"BOLT manifest changed")
    return dict(compiler=original[0],profile=data[0],files=sha(base/"files.cc"),lexer=sha(base/"lex.cc"))


def trial(root,args):
    image=root/"experiment"
    source=root/"inputs"
    edits.qml.ENV.update(QT_HASH_SEED="0",LC_ALL="C.UTF-8")
    runtime=build(args.release,args.trial,image)
    plain=base.baseline(root,args.plain)
    tools={"plain":plain,"reference":REFERENCE,"lab4":args.release/LIB/"nested","trial":image/LIB/"nested"}
    ids={k:compiler(t) for k,t in tools.items()}
    require(len({s["cc1plus"] for s in ids.values()})==4,"four compiler controls")
    doc=dict(format=1,jobs=2,mode=args.mode,compiler=ids,client=sha(image/LAUNCH),scripts=scripts(),
             runtime=runtime,rebase=before_layout(args.trial),qt={},changes=[],products=[],runs=[])
    jobs=base.setup(root,Namespace(source=args.source,private=args.private,mode="full",profile="debug"),doc["qt"])
    flags=list(jobs[0].flags)
    require(all(list(j.flags)==flags for j in jobs),"unequal flags")
    doc["options"]=digest(b"\0".join(x.replace(str(root),"<ROOT>").encode() for x in flags))
    (source/"CMakeLists.txt").write_text("cmake_minimum_required(VERSION 3.20)\n"
        "project(controls LANGUAGES CXX)\nadd_library(controls STATIC\n  "+"\n  ".join(sorted(qt.CPP))+"\n)\n")
    orig,changes=sequence(source)
    doc["changes"]=[(k,digest(raw)) for k,raw in changes]
    for order in ORDERS[args.mode]:
        for side in order:
            img=image if side in ("trial","checked") else args.release if side=="lab4" else None
            run_one(root,flags,plain if side=="plain" else REFERENCE,img,side,doc,orig,changes)
    show(doc["runs"])
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for key in ("release","trial","source","private","plain","report"):
        p.add_argument(key,type=Path)
    p.add_argument("--mode",choices=ORDERS,required=True)
    opts=p.parse_args()
    require(not opts.report.exists(),"existing report")
    with TemporaryDirectory() as folder:
        result=trial(Path(folder).resolve(),opts)
    save(result,opts.report)
