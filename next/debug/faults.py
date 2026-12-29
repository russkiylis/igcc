#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Inject a bad in-memory result into a test process. Never modify an installed compiler."""
from argparse import ArgumentParser
from dataclasses import replace
from hashlib import sha256
import gzip
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile
from time import monotonic
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from stage import VERSION, need
from smoke import ENV, digest, run

LIB=Path("/usr/lib/igcc-lab")
LAUNCH=Path("/usr/bin/igcc-lab-launch")
CASES={"obj":"mismatch","deps":"mismatch","changed":"ValueError","wait":"compiler unavailable",
       "pipe":"BrokenPipeError"}
CMAKE="""cmake_minimum_required(VERSION 3.20)
project(rollback LANGUAGES CXX)
add_executable(testapp main.cpp)
target_compile_options(testapp PRIVATE -O0 -g)
"""
SOURCE='#include "shared.h"\nint main() { return base+%d; }\n'


def child(case,folder,report):
    # Only in the private test process. The compiler and client on disk stay intact.
    sys.path.insert(0,str(LIB))
    import session
    import editor
    import pipeline
    real=editor.compile_edit

    def damage(*args):
        if case=="wait":
            raise subprocess.TimeoutExpired("test compiler",1)
        if case=="pipe":
            raise BrokenPipeError("test pipe")
        if case=="changed":
            # Model a last-byte verification failure after successful assembly.
            with patch.object(pipeline,"complete",return_value=False):
                return real(*args)
        result=real(*args)
        need(result.status==0 and result.obj and result.deps,"missing candidate")
        return replace(result,**{case:getattr(result,case)+b"invalid-candidate-bytes"})

    with patch.object(editor,"compile_edit",damage):
        return session.main([str(folder),"-j2","--check","--overlap","--report",str(report)],edit=True)


def execute(folder,n):
    run([folder/"testapp"],folder,13+n)
    obj="CMakeFiles/testapp.dir/main.cpp.o"
    deps=run(["ninja","-t","deps",obj],folder).splitlines()
    need(b"(VALID)" in deps[0] and b"shared.h" in b"\n".join(deps[1:]),"bad dependencies")
    return dict(obj=digest((folder/obj).read_bytes()),deps=digest(b"\n".join(deps[1:])),
                binary=digest((folder/"testapp").read_bytes()),status=13+n)


def prompt(proc):
    end=monotonic()+60
    data=b""
    while b"Enter to rebuild" not in data:
        seconds=end-monotonic()
        need(seconds>0 and select.select([proc.stderr],[],[],seconds)[0],"session timeout")
        read=os.read(proc.stderr.fileno(),8192)
        need(read,("session error",data[-500:]))
        data=(data+read)[-4096:]


def exercise(root):
    src,folder=root/"src",root/"out"
    src.mkdir()
    (src/"CMakeLists.txt").write_text(CMAKE)
    (src/"shared.h").write_text("constexpr int base=13;\n")
    path=src/"main.cpp"
    def write(n):
        path.write_text(SOURCE%n)
    write(2)
    run(["cmake","-S",src,"-B",folder,"-G","Ninja","-DCMAKE_CXX_COMPILER=/usr/bin/ig++",
         "-DCMAKE_CXX_COMPILER_LAUNCHER="+str(LAUNCH),"-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
         "-DCMAKE_BUILD_TYPE=","-DCMAKE_UNITY_BUILD=OFF","-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON"],root)
    doc=dict(format=1,script=digest(Path(__file__).read_bytes()),launcher=digest(LAUNCH.read_bytes()),
             cc1plus=digest((LIB/"cc1plus").read_bytes()),controls=[],cases={})
    for n in (1,2):
        write(n)
        run(["cmake","--build",folder,"-j2"],root)
        doc["controls"].append(execute(folder,n))
    for name in CASES:
        run(["cmake","--build",folder,"--target","clean","-j2"],root)
        write(1)
        out=root/(name+".json")
        cmd=[sys.executable,"-I","-B",HERE/"faults.py","--child",name,"--folder",folder,out]
        with TemporaryFile() as log,subprocess.Popen(cmd,cwd=folder,env=ENV,stdin=subprocess.PIPE,
                stdout=log,stderr=subprocess.PIPE,start_new_session=True) as proc:
            try:
                prompt(proc)
                results=[execute(folder,1)]
                write(2)
                last,_=proc.communicate(input=b"\n",timeout=60)
                need(not last,"unexpected data")
                results.append(execute(folder,2))
                need(results==doc["controls"],"fallback changed the build")
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid,signal.SIGKILL)
                    proc.wait()
        raw=out.read_bytes()
        need(out.stat().st_mode&0o777==0o600 and not any(word in raw for word in
             (os.fsencode(root),b"invalid-candidate",b"main.cpp",b"test pipe",b"test compiler")),"report leak")
        data=json.loads(raw)
        doc["cases"][name]=dict(report=data,exit=proc.returncode,programs=results)
        print(name,proc.returncode,data["steps"][-1]["results"],flush=True)
    return doc


def validate(doc,engine,client):
    need(doc["format"]==1 and doc["script"]==sha256(Path(__file__).read_bytes()).hexdigest()
         and doc["cc1plus"]==engine and doc["launcher"]==client and set(doc["cases"])==set(CASES),
         "fault test inputs")
    a,b=doc["controls"]
    need((a["status"],b["status"])==(14,15) and a["obj"]!=b["obj"] and a["binary"]!=b["binary"]
         and a["deps"]==b["deps"] and all(len(x[k])==64 for x in (a,b) for k in ("obj","binary","deps")),
         "missing independent outputs")
    for case,label in CASES.items():
        r=doc["cases"][case]
        report=r["report"]
        need(r["programs"]==doc["controls"] and report["version"]==VERSION and report["format"]==1
             and report["mode"]=="edit" and report["interactive"] and report["check"] and report["overlap"]
             and report["jobs"]==2 and report["close_ns"]>0,"different output or test mode")
        first,second=report["steps"]
        need(first["status"]==0 and first["results"]=={"initial build":1} and
             second["results"]=={label:1} and second["status"]==r["exit"]==int(label=="mismatch")
             and second["served"]==second["reused"]==second["verified"]==0 and
             second["direct"]==second["launched"]==1,"wrong final status or launcher action")
        event,=second["events"]
        need(event["result"]==label and event["mode"]=="single" and event["overlap"] and
             event.get("different",[])==([case] if label=="mismatch" else []),"wrong mismatch reason")
    print("5 injected failures, including 2 mismatches, all final program and dependency checks passed")


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("output",type=Path)
    cli.add_argument("--child",choices=CASES)
    cli.add_argument("--folder",type=Path)
    opts=cli.parse_args()
    if opts.child:
        sys.exit(child(opts.child,opts.folder,opts.output))
    need(not opts.output.exists(),"existing output")
    with TemporaryDirectory() as tmp:
        data=exercise(Path(tmp).resolve())
    with opts.output.open("xb") as f:
        f.write(gzip.compress((json.dumps(data,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
    validate(data,data["cc1plus"],data["launcher"])
