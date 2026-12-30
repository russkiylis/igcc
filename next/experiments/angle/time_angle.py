#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure real Qt Creator C++ commands, linked into a small executable."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import angle_build as a
import sources as src
from angle_build import HERE, ROOT, digest, need
sys.path.insert(0,str(HERE.parent/"pool"))
from time_pool import CXX, ENGINE, LAUNCH, edits, idle, qml, totals

APP="check_commands"
LIB="libcommands.a"
SIDES=("gnu","exp2","lab5","angle")
ORDERS={
    "screen":[("lab5","angle")],
    "first":[("lab5","angle")],
    "balanced":[tuple(SIDES[(i+j)%4] for j in (0,1,3,2)) for i in range(4)],
    "check":[("angle",)],
}
FILES=("time_angle.py","angle_build.py","build","sources.py","survey.py","results/survey.json",
       "project.cmake","probe.cpp","../pool/time_pool.py","../../launch/edits.py",
       "../../launch/projects.py","../../lab/build_app.py","../layout/optimize","../../headers/assemble.py")


def scripts():
    paths=[HERE/k for k in FILES]+[ROOT/v for v in a.SUPPORT]+[a.HEADER]
    paths+=list((ROOT/"compiler/lab5").rglob("*.cc"))
    return {str(p.resolve().relative_to(ROOT)):digest(p.read_bytes()) for p in sorted(paths)}


def call(root,cmd):
    p=subprocess.run(cmd,capture_output=True,cwd=root,env=qml.ENV,timeout=120)
    need(not p.returncode,("command failed",p.returncode,p.stdout[-600:],p.stderr[-600:]))
    return p.stdout


def configure(folder,source,private,tool,whole,active):
    need(not folder.exists(),"expected clean build")
    params=["cmake","-S",source,"-B",folder,"-G","Ninja","-DCMAKE_BUILD_TYPE=Debug",
            "-DCMAKE_CXX_COMPILER="+str(tool),"-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
            "-DCMAKE_AUTOGEN_PARALLEL=2","-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON","-DCMAKE_UNITY_BUILD=OFF",
            "-DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=mold","-DCMAKE_CXX_FLAGS_DEBUG=-O0 -g",
            "-DCMAKE_AR=/usr/bin/ar","-DCMAKE_RANLIB=/usr/bin/ranlib","-DWHOLE="+("ON" if whole else "OFF")]
    if whole:
        base=private/"usr/include/x86_64-linux-gnu/qt6/QtCore/6.8.2"
        need((base/"QtCore/private/qcore_unix_p.h").is_file(),"Qt private headers")
        params.append("-DQT_CORE_PRIVATE="+str(base))
    if active:
        params.append("-DCMAKE_CXX_COMPILER_LAUNCHER="+str(LAUNCH))
    call(source,params)
    tasks=json.loads((folder/"compile_commands.json").read_bytes())
    args={}
    objects={}
    for row in tasks:
        driver,*flags=shlex.split(row["command"])
        target=row["output"]
        need(driver==str(tool) and row["directory"]==str(folder) and flags[-4:]==["-o",target,"-c",row["file"]]
             and [s for s in flags if s.startswith("-O")]==["-O0"]
             and [s for s in flags if s.startswith("-g")]==["-g"]
             and any(s in ("-std=gnu++20","-std=c++20") for s in flags)
             and not any(q in row["command"] for q in (".gch","cmake_pch","Unity/","ccache "))
             and not (folder/target).exists(),"unexpected CMake command")
        objects[Path(row["file"]).name]=target
        args[target]=flags
    need(len(objects)==len(args)==len(tasks)==(48 if whole else 19),("units",len(objects),len(tasks)))
    commands=call(folder,["ninja","-t","commands"])
    need(b"-fuse-ld=mold" in commands and b"-o check_commands " in commands,"link command")
    key=json.dumps(args,sort_keys=True).replace(str(source.parent),"<ROOT>").encode()
    return objects,digest(key)


def snapshot(folder,objects,step):
    answer=call(folder,[folder/APP])
    need(answer==b"%d %d\n"%tuple(src.OBSERVED[step]),("executable result",answer))
    deps={}
    for block in call(folder,["ninja","-t","deps"]).split(b"\n\n"):
        if not block.strip():
            continue
        head,*body=block.strip().splitlines()
        target=head.split(b": #deps ",1)[0].decode()
        if target not in objects.values():
            continue
        need(b"(VALID)" in head and body and all(b".gch" not in x for x in body),"missing dependency")
        deps[target]=dict(count=len(body),deps=digest(b"\n".join(x.strip() for x in body)))
    need(len(deps)==len(objects),("dependency records",len(deps)))
    return dict(objects={k:dict(deps[t],obj=digest((folder/t).read_bytes())) for k,t in objects.items()},
                lib=digest((folder/LIB).read_bytes()),app=digest((folder/APP).read_bytes()),
                result=list(map(int,answer.split())))


def delta(previous,p,k):
    need(all(p[name]!=previous[name] for name in ("lib","app","result")) and
         p["objects"].keys()==previous["objects"].keys(),"stale executable or changed build")
    changed=[]
    for name,item in p["objects"].items():
        old=previous["objects"][name]
        need((old["deps"],old["count"])==(item["deps"],item["count"]),"changed dependencies")
        if old["obj"]!=item["obj"]:
            changed.append(name)
    need(changed==[k],("wrong recompilation",changed))


def edges(raw,objects,wanted):
    table={}
    for line in raw.splitlines():
        if line.startswith(b"#"):
            continue
        x,y,_,key,_=line.split(b"\t")
        key=key.decode()
        if key in objects.values() or key in (APP,LIB):
            need(key not in table and 0<=int(x)<=int(y),"bad Ninja timestamps")
            table[key]=(int(x),int(y))
    group=list(objects.values()) if not wanted else [objects[wanted]]
    need(set(table)=={APP,LIB,*group},("unexpected edges",list(table)))
    return {k:table[v] for k,v in [(n,f) for n,f in objects.items() if f in group]+[(APP,APP),(LIB,LIB)]}


def record(root,o):
    qml.ENV.update(QT_HASH_SEED="0",LC_ALL="C.UTF-8")
    lib=root/"engine"
    runtime=a.runtime(lib,o.native/"next/bolt/cc1plus")
    tool={"gnu":qml.baseline(root,o.plain),"exp2":CXX,"lab5":ENGINE/"nested","angle":lib/"nested"}
    compiler={n:qml.compiler(path) for n,path in tool.items()}
    need(len({d["cc1plus"] for d in compiler.values()})==4,"four compiler choices")
    doc=dict(format=1,jobs=2,mode=o.mode,archive=src.old.ARCHIVE_SHA,compiler=compiler,
             launcher=digest(LAUNCH.read_bytes()),runtime=runtime,scripts=scripts(),runs=[],products=[],
             lexical=digest((o.native/"src"/a.LEX).read_bytes()),
             original=digest((o.native/"next/cc1plus").read_bytes()),profile=digest(o.profile.read_bytes()))
    need(doc["profile"]==a.PROFILE and doc["lexical"]==digest(a.changed((ROOT/a.LEX).read_bytes())),
         "different source or profile")
    source=root/"inputs"
    folder=root/"build"
    doc["sources"]=src.extract(o.archive,source)
    clean,changes=src.modifications(source)
    doc["changes"]=[[k,digest(raw)] for k,raw in changes]
    for order in ORDERS[o.mode]:
        for side in order:
            for k,raw in clean.items():
                (source/"commands"/k).write_bytes(raw)
            live=side in ("lab5","angle")
            files,opts=configure(folder,source,o.private,CXX if live else tool[side],o.mode!="screen",live)
            need(doc.setdefault("options",opts)==opts,"different flags")
            program=lib if side=="angle" else ENGINE
            route=["/usr/bin/python3","-IB",program/"entry.py","edit",folder,"--overlap"]
            row=dict(side=side,steps=[])
            mode=("checked" if o.mode=="check" else "live") if live else "default"
            log=folder/".ninja_log"
            last=log.read_bytes() if log.exists() else b""
            with edits.builder(root,folder,mode,row,interactive_command=route if live else None) as step:
                for i,(name,blob) in enumerate([("",b""),*changes]):
                    if i:
                        (source/"commands"/name).write_bytes(blob)
                    elapsed=step()
                    mem=idle()
                    now=log.read_bytes()
                    graph=edges(edits.recent(last,now),files,name)
                    last=now
                    product=snapshot(folder,files,i)
                    if i:
                        delta(doc["products"][i-1],product,name)
                    if not doc["runs"]:
                        doc["products"].append(product)
                    baseline=doc["products"][i]
                    need(product==baseline,("different products",side,i,
                         [k for k in files if product["objects"][k]!=baseline["objects"][k]]))
                    row["steps"].append(dict(ns=elapsed,idle=mem,edges=graph,products=edits.fingerprint(product)))
            need(idle()["count"]==0,"leftover process")
            if live:
                need(all(not t["status"] and "mismatch" not in t["results"] for t in row["report"]["steps"]),
                     "live session mismatch")
            doc["runs"].append(row)
            print(side,*[round(n/1e9,3) for n in totals(row)],
                  [e["results"] for e in row.get("report",{}).get("steps",[])],flush=True)
            shutil.rmtree(folder)
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for name in ("archive","native","plain","private","profile","output"):
        p.add_argument(name,type=Path)
    p.add_argument("--mode",required=True,choices=ORDERS)
    o=p.parse_args()
    need(not o.output.exists(),"new result required")
    with TemporaryDirectory() as t:
        d=record(Path(t).resolve(),o)
    raw=json.dumps(d,sort_keys=True,separators=(",",":")).encode()
    with o.output.open("xb") as f:
        f.write(gzip.compress(raw,mtime=0))
