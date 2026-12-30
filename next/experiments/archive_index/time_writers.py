#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure the new writer through real archive and link steps on 48 unmodified CMake jobs."""
from argparse import ArgumentParser
from contextlib import ExitStack
import gzip
import json
from pathlib import Path
import shlex
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"angles"))
import compare as bench
import index_trial as ar
from index_trial import sha, digest, need, qt
from time_angle import src

RECIPE=HERE/"archive.cmake"
EDIT=(2,3,3,7,4,1,5,6,6,2,7,4,8,0,9,5)
STANDARD=(("gnu","gnu"),("exp2","gnu"),("lab6","gnu"),("lab6","native"))
FAST=(("gnu","native"),("exp2","native"),("lab6","native"),("lab6","llvm"))
ORDERS={
    "pilot":[STANDARD[2:]],
    "balanced":[tuple(STANDARD[(i+j)%4] for j in (0,1,3,2)) for i in range(4)],
    "writers":[FAST,FAST[::-1]],
    "check":[(("lab6","native"),)],
}


def sequence(mode):
    numbers=EDIT[:4] if mode=="pilot" else EDIT
    keys=[src.STATE,src.TEXT]*(len(numbers)//2)
    results=[[-1,8]]
    for i,n in enumerate(numbers):
        a,b=results[-1]
        results.append([a,n] if i%2 else [-n,b])
    return keys,results


def edits(folder,mode):
    clean={name:(folder/"commands"/name).read_bytes() for name in (src.STATE,src.TEXT)}
    changes=[]
    keys,_=sequence(mode)
    for name,n in zip(keys,EDIT):
        old,new=(b"m_stateInstanceId(-1)",b"m_stateInstanceId(-%d)"%n) if name==src.STATE else (
                 b"return m_text;",b"return m_text.left(%d);"%n)
        need(clean[name].count(old)==1,"changed method")
        changes.append((name,clean[name].replace(old,new)))
    return clean,changes


def configuration(native,llvm,plans,records):
    configured=qt.configure
    call=qt.call

    def select(folder,source,private,tool,whole,active):
        key=next(plans)
        def invoke(cwd,args):
            if args[0]=="cmake":
                if key=="native":
                    args=[*args,"-DCMAKE_PROJECT_INCLUDE="+str(RECIPE),
                          "-DIGCC_ARCHIVE_PROGRAM="+str(native),"-DIGCC_ARCHIVE_STRICT=ON"]
                elif key=="llvm":
                    args=[*args,"-DCMAKE_PROJECT_INCLUDE="+str(llvm)]
                else:
                    need(key=="gnu","writer")
            return call(cwd,args)
        with patch.object(qt,"call",invoke):
            files,flags=configured(folder,source,private,tool,whole,active)
        cmd=shlex.split(call(folder,["ninja","-t","commands",qt.LIB]).splitlines()[-1].decode())
        binary={"native":str(native),"llvm":ar.LLVM,"gnu":ar.GNU}[key]
        i=cmd.index(binary)
        end=cmd.index("&&",i) if "&&" in cmd[i:] else len(cmd)
        need(cmd[i+1:i+3]==[{"native":"--native","llvm":"qcsD","gnu":"qc"}[key],qt.LIB],
             ("archive options",cmd[i:i+3]))
        members=cmd[i+3:end]
        need(len(members)==47 and set(members)==set(files.values())-{files["probe.cpp"]} and
             (cmd.count("/usr/bin/ranlib")==int(key=="gnu")) and
             (key!="gnu" or cmd[end+1:end+3]==["/usr/bin/ranlib",qt.LIB]),"archive recipe")
        records.append([Path(m).name for m in members])
        return files,flags
    return select


def run(root,o):
    native,llvm=root/"igcc-archive",root/"llvm.cmake"
    qt.call(root,["/usr/bin/g++-14",*ar.FLAGS,ar.CODE,"-o",native])
    llvm.write_text('set(CMAKE_CXX_ARCHIVE_CREATE "' + ar.LLVM +
                    ' qcsD <TARGET> <LINK_FLAGS> <OBJECTS>")\nset(CMAKE_CXX_ARCHIVE_FINISH "")\n')
    schedule=ORDERS[o.mode]
    keys,results=sequence(o.mode)
    normal=[tuple(k for k,v in order) for order in schedule]
    writers=[w for order in schedule for k,w in order]
    records=[]
    with ExitStack() as stack:
        stack.enter_context(patch.object(src,"KEYS",keys))
        stack.enter_context(patch.object(src,"OBSERVED",results))
        stack.enter_context(patch.object(src,"modifications",lambda folder:edits(folder,o.mode)))
        stack.enter_context(patch.dict(bench.ORDERS,{o.mode:normal}))
        stack.enter_context(patch.object(qt,"configure",configuration(native,llvm,iter(writers),records)))
        d=bench.record(root,o)
    for r,w,files in zip(d["runs"],writers,records,strict=True):
        r["writer"]=w
        need(d.setdefault("members",files)==files,"different archive order")
    d.update(writer_code=sha(Path(__file__)),recipe=sha(RECIPE),binary=sha(native),meta=ar.tools(root))
    return d


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for k in ("archive","unpacked","plain","private","out"):
        p.add_argument(k,type=Path)
    p.add_argument("--mode",choices=ORDERS,required=True)
    opt=p.parse_args()
    need(not opt.out.exists(),"new result")
    with TemporaryDirectory() as tmp:
        result=run(Path(tmp).resolve(),opt)
    with opt.out.open("xb") as f:
        f.write(gzip.compress(json.dumps(result,sort_keys=True,separators=(",",":")).encode(),mtime=0))
