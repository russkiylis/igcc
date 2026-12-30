#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure archive creation alone using the real debug objects from a linked Qt test."""
from argparse import ArgumentParser
from hashlib import file_digest
import gzip
import json
import os
from pathlib import Path
import shlex
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"angle"))
import time_angle as qt
from time_angle import need, digest, CXX, APP, LIB, call

CODE=qt.ROOT/"compiler/experimental/archive.cc"
MODES=("gnu","once","native","llvm")
ORDERS=tuple(tuple(MODES[(k+d)%4] for d in (0,1,3,2)) for k in range(4))
FLAGS=("-O3","-std=c++17","-Wall","-Wextra","-Werror","-pedantic")
GNU="/usr/bin/ar"
LLVM="/usr/bin/llvm-ar-19"


def sha(file):
    with file.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def tools(data):
    return dict(source=sha(CODE),runner=sha(Path(__file__)),flags=list(FLAGS),
                compiler=qt.qml.compiler(CXX),gnu=call(data,[GNU,"--version"]).splitlines()[0].decode(),
                llvm=call(data,[LLVM,"--version"]).splitlines()[0].decode())


def recipes(native,path,inputs):
    return {
        "gnu":[[GNU,"qc",path,*inputs],["/usr/bin/ranlib",path]],
        "once":[[GNU,"qcsD",path,*inputs]],
        "native":[[native,"--native",path,*inputs]],
        "llvm":[[LLVM,"qcsD",path,*inputs]],
    }


def members(tree,files):
    cmd=shlex.split(call(tree,["ninja","-t","commands",LIB]).splitlines()[-1].decode())
    start=cmd.index(GNU)
    end=cmd.index("&&",start)
    inputs=cmd[start+3:end]
    need(cmd[start+1:start+3]==["qc",LIB] and cmd[end+1:end+3]==["/usr/bin/ranlib",LIB] and
         len(inputs)==47 and set(inputs)==set(files.values())-{files["probe.cpp"]},"archive recipe")
    return inputs


def run(root,archive,private,mode):
    qt.qml.ENV.update(QT_HASH_SEED="0",LC_ALL="C.UTF-8")
    native,source,tree=root/"igcc-archive",root/"inputs",root/"build"
    meta=tools(root)
    call(root,["/usr/bin/g++-14",*FLAGS,CODE,"-o",native])
    inputs=qt.src.extract(archive,source)
    files,opts=qt.configure(tree,source,private,CXX,True,False)
    call(tree,["ninja","-j2",APP])
    order=members(tree,files)
    product=qt.snapshot(tree,files,0)
    original=tree/LIB
    need(sha(original)==product["lib"],"reference archive")
    names=[Path(k).name for k in order]
    dst=tree/"candidate.a"
    commands=recipes(native,dst,order)
    rounds=ORDERS if mode=="full" else (MODES,)
    doc=dict(format=1,mode=mode,meta=meta,options=opts,sources=inputs,binary=sha(native),jobs=2,
             inputs=qt.scripts(),names=names,product=product,size=original.stat().st_size,runs=[])
    # Keep the control archive until every measured writer has finished.
    for rotation in rounds:
        for key in rotation:
            start=monotonic_ns()
            for cmd in commands[key]:
                call(tree,cmd)
            ns=monotonic_ns()-start
            doc["runs"].append(dict(side=key,ns=ns,sha=sha(dst),size=dst.stat().st_size))
            print(key,round(ns/1e6,2),dst.stat().st_size,doc["runs"][-1]["sha"][:12],flush=True)
            if not (root/key).exists():
                dst.rename(root/key)
            else:
                dst.unlink()
    link=shlex.split(call(tree,["ninja","-t","commands",APP]).splitlines()[-1].decode())
    begin=next(i for i,s in enumerate(link) if s.endswith("/ig++"))
    end=link.index("&&",begin) if "&&" in link[begin:] else len(link)
    need(LIB in link[begin:end] and APP in link[begin:end],"link inputs")
    doc["outputs"]={}
    for key in MODES:
        saved=root/key
        out=call(tree,[GNU,"t",saved]).decode().splitlines()
        need(out==names,"object order")
        if key!="llvm" and sha(saved)!=product["lib"]:
            with original.open("rb") as a,saved.open("rb") as b:
                offset=0
                while True:
                    x,y=a.read(65536),b.read(65536)
                    if x!=y:
                        p=next((i for i,(u,w) in enumerate(zip(x,y)) if u!=w),min(len(x),len(y)))
                        raise ValueError(("archive differs",key,offset+p,len(x),len(y),
                                          x[max(p-10,0):p+15],y[max(p-10,0):p+15]))
                    need(x,"comparison")
                    offset+=len(x)
        os.replace(saved,original)
        call(tree,link[begin:end])
        exe=tree/APP
        need(sha(exe)==product["app"] and call(tree,[exe])==b"-1 8\n","different program")
        doc["outputs"][key]=dict(app=sha(exe),members=out)
    return doc


def summary(d):
    return {k:round(median(e["ns"] for e in d["runs"] if e["side"]==k)/1e6,2) for k in MODES}


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    for k in ("archive","private","output"):
        parser.add_argument(k,type=Path)
    parser.add_argument("--mode",choices=("screen","full"),required=True)
    o=parser.parse_args()
    need(not o.output.exists(),"destination exists")
    with TemporaryDirectory() as temp:
        d=run(Path(temp).resolve(),o.archive.resolve(),o.private.resolve(),o.mode)
    with o.output.open("xb") as f:
        f.write(gzip.compress(json.dumps(d,sort_keys=True,separators=(",",":")).encode(),mtime=0))
    print(summary(d))
