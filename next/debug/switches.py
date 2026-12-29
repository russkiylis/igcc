#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Switch between debug-enabled nested parsers of unequal name lengths. Force compiler failures."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import os
import re
import select
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile
from time import monotonic

from smoke import LIB, ENV, digest, need, run

NAMES=("a","much_longer_translation_unit","z_end")
FLAGS={"normal":"-g","four":"-g -gdwarf-4","none":"-g0","terse":"-g1"}
DELTAS=(
    (0,7,"ok"), (0,9,"ok"), (1,2,"ok"), (1,4,"ok"), (2,3,"ok"),
    (0,11,"ok"), (1,5,"compiler"), (1,6,"ok"), (1,8,"assembler"),
    (1,9,"ok"), (0,13,"warning"), (2,5,"ok"), (1,2,"ok"),
    (2,7,"refresh"), (0,17,"ok"),
)
MESSAGES={"compiler":'#error edit-compiler-error\n', "warning":'#warning edit-warning\n',
          "assembler":'__asm__(".error \\"edit-assembler-error\\"");\n'}
TARGET="nested"


def write(src,i,value,kind):
    name=NAMES[i]
    text=f'#include "{name}.h"\n#include "last.h"\n'
    text+=MESSAGES.get(kind,"")
    text+=f'extern "C" __attribute__((used,noinline)) int fn{i}() {{ return add({value}); }}\n'
    (src/(name+".cpp")).write_text(text)


def setup(root,flags,launcher):
    src=root/"src"
    folder=root/"build"
    src.mkdir()
    names=" ".join(t+".cpp" for t in NAMES)
    (src/"CMakeLists.txt").write_text("""cmake_minimum_required(VERSION 3.20)
project(switches LANGUAGES CXX)
add_executable(nested main.cpp """+names+")\n")
    (src/"common.h").write_text("#pragma once\nstruct Shared { int a; };\n")
    (src/"last.h").write_text("#pragma once\nstatic int add(int n){ return n+1; }\n")
    (src/"main.cpp").write_text('extern "C" int fn0(),fn1(),fn2();\n'
                               'int main(){ return fn0()+fn1()+fn2(); }\n')
    for i,name in enumerate(NAMES):
        (src/(name+".h")).write_text('#pragma once\n#include "common.h"\n'
                                    'static const char here[] = __FILE__;\n')
        write(src,i,0,"ok")
    run(["cmake","-S",src,"-B",folder,"-G","Ninja","-DCMAKE_CXX_COMPILER=/usr/bin/ig++",
         "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON","-DCMAKE_CXX_FLAGS=-O0 "+flags,
         "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON","-DCMAKE_UNITY_BUILD=OFF",
         "-DCMAKE_CXX_COMPILER_LAUNCHER="+str(launcher)],root)
    return src,folder


def products(folder,src,values,debug):
    binary=folder/TARGET
    run([binary],folder,3+sum(values))
    table=run(["nm","--defined-only",binary],folder).decode()
    files={}
    for i,name in enumerate(NAMES):
        obj=folder/"CMakeFiles/nested.dir"/(name+".cpp.o")
        addr,=re.findall(r"^([0-9a-f]+) [Tt] fn"+str(i)+r"$",table,re.M)
        raw=run(["addr2line","-f","-e",binary,"0x"+addr],folder).decode().splitlines()
        need(raw[0]=="fn"+str(i),"wrong symbol")
        file,_,row=raw[1].rpartition(":")
        if debug:
            need(file==str(src/(name+".cpp")) and row in ("3","4"),("bad line table",name,raw))
        else:
            need(file=="??","unexpected location without debug info")
        files[name]=dict(object=digest(obj.read_bytes()),line=row)
    return dict(exe=digest(binary.read_bytes()),files=files,exit=3+sum(values))


def wait(p,log):
    deadline=monotonic()+45
    text=b""
    while b"Enter to rebuild" not in text:
        rem=deadline-monotonic()
        need(rem>0 and select.select([p.stderr],[],[],rem)[0],"timeout")
        data=os.read(p.stderr.fileno(),32768)
        if not data:
            log.seek(max(0,log.tell()-700))
            raise ValueError(("early exit",text[-700:],log.read()))
        text=(text+data)[-4096:]


def run_series(root,mode,engine,launcher,check):
    root.mkdir()
    src,folder=setup(root,FLAGS[mode],launcher)
    report=root/"session.json"
    args=["/usr/bin/python3","-IB",engine/"entry.py","edit",folder,"-j2","--overlap","--verbose",
          "--report",report]
    if check:
        args+=["--check"]
    results=[]
    values=[0]*3
    with TemporaryFile() as log,subprocess.Popen(args,cwd=folder,env=ENV,stdin=subprocess.PIPE,stdout=log,
            stderr=subprocess.PIPE,start_new_session=True) as p:
        try:
            for j,(i,value,kind) in enumerate([(-1,0,"initial"),*DELTAS]):
                if j:
                    write(src,i,value,kind)
                    p.stdin.write(b"r\n" if kind=="refresh" else b"\n")
                    p.stdin.flush()
                wait(p,log)
                data=report.read_bytes()
                need(os.fsencode(root) not in data and not any(k in data for k in
                     (b"edit-compiler-error",b"edit-assembler-error",b"edit-warning",b".cpp")),"report privacy")
                doc=json.loads(data)
                row=doc["steps"][-1]
                need(len(doc["steps"])==j+1 and doc["overlap"] and doc["version"]=="0.5.1~lab4"
                     and doc["check"]==check and row["verified"]==check*row["served"],"runner state")
                if j==0:
                    need(row["served"]==3 and not row["status"] and row["direct"]==1,
                         ("not grouped",row["results"]))
                else:
                    ev,=row["events"]
                    need(ev["mode"]=="nested" and ev.get("body") and ev.get("overlap"),
                         ("not streamed",mode,j,ev))
                    if kind in MESSAGES:
                        need(row["direct"]==1 and row["served"]==0 and ev["result"]=="diagnostic"
                             and ev["diagnostic_bytes"]>0 and len(ev["diagnostic_sha256"])==64
                             and bool(row["status"])==(kind!="warning"),("wrong fallback",mode,j,ev))
                    else:
                        need(row["served"]==1 and ev["result"]=="shared" and not row["status"]
                             and ev["bytes"]>0 and ev["trial_ns"]==ev["frontend_ns"]+ev["assemble_ns"]
                             and 0<ev["compare_ns"]<ev["assemble_ns"],("bad compile",mode,j,ev))
                if row["status"]:
                    results.append(None)
                    continue
                if j:
                    values[i]=value
                products_now=products(folder,src,values,mode!="none")
                if check and j and kind not in MESSAGES:
                    need(products_now["files"][NAMES[i]]["object"]==ev["object"],"wrong installed object")
                results.append(products_now)
            p.stdin.write(b"q\n")
            p.stdin.flush()
            need(p.wait(timeout=20)==0,"session exit")
        finally:
            if p.poll() is None:
                p.kill()
        log.seek(0)
        text=log.read()
        need(all(s in text for s in (b"edit-compiler-error",b"edit-assembler-error",b"edit-warning"))
             and b"igcc-resume:" not in text,"missing diagnostic")
    final=json.loads(report.read_bytes())
    need(final["steps"]==doc["steps"] and final["close_ns"]>0,"closing report")
    run(["cmake","--build",folder,"--clean-first","-j2"],root)
    need(products(folder,src,values,mode!="none")==results[-1],"clean rebuild differs")
    print(mode,"check",check,len(results),"steps, diagnostics, program and source lines checked",flush=True)
    return dict(mode=mode,check=check,steps=results,report=final)


if __name__=="__main__":
    c=ArgumentParser(description=__doc__)
    c.add_argument("--engine",type=Path,default=LIB)
    c.add_argument("--launcher",type=Path,default=Path("/usr/bin/igcc-lab-launch"))
    c.add_argument("--out",type=Path,required=True)
    c.add_argument("--modes",nargs="+",choices=FLAGS,default=list(FLAGS))
    o=c.parse_args()
    engine,launcher=o.engine.resolve(strict=True),o.launcher.resolve(strict=True)
    need(not o.out.exists(),"existing output")
    obj=dict(format=1,script=digest(Path(__file__).read_bytes()),cc1plus=digest((engine/"cc1plus").read_bytes()),
             launcher=digest(launcher.read_bytes()),sessions=[])
    with TemporaryDirectory() as tmp:
        for mode in o.modes:
            for check in (False,True):
                row=run_series(Path(tmp)/str(len(obj["sessions"])),mode,engine,launcher,check)
                obj["sessions"].append(row)
    with o.out.open("xb") as f:
        f.write(gzip.compress((json.dumps(obj,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
