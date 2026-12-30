#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run every GCC 16 C++ dialect through a local header that includes <interface.hpp>."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

import compare
import languages as suite
from compare import run, digest, need, edits

UNITS=("main","lib","paths")


def inputs():
    return {str(f.relative_to(compare.lab.NEXT.parent)):digest(f.read_bytes())
            for f in (Path(__file__),Path(suite.__file__),Path(edits.__file__),
                      suite.TEST/"dialects.py",compare.lab.NEXT/"tests/standards.py")}


def setup(src):
    suite.setup(src)
    add=[]
    for i in range(len(suite.CASES)):
        folder=src/f"case{i}"
        for n,unit in enumerate(UNITS):
            path=folder/(unit+".cpp")
            old=path.read_text()
            need(old.startswith(suite.START),"unexpected include")
            h=folder/(unit+".h")
            h.write_text("#pragma once\n#include <interface.hpp>\n"
                         f"enum {{ only_{unit} = {n+1} }};\n")
            path.write_text('#include "'+unit+'.h"\n'+
                            f"typedef int check_{unit}[only_{unit} == {n+1} ? 1 : -1];\n"+
                            old[len(suite.START):])
        add.append(f"target_include_directories(case{i} PRIVATE case{i})")
    file=src/"CMakeLists.txt"
    text=file.read_text()
    need(text.count("-O1 -g0")==len(suite.CASES),"dialect flags")
    file.write_text(text.replace("-O1 -g0","-O0 -g")+"\n".join(add)+"\n")
    return {str(p.relative_to(src)):digest(p.read_bytes()) for p in src.rglob("*") if p.is_file()}


def record(root,opt):
    raw=opt.options.read_bytes()
    need(digest(raw)==suite.SOURCE_SHA and set(re.findall(r"^std=(\S*\+\+\S+)$",raw.decode(),re.M))
         ==set(suite.DIALECTS),"GCC 16.2 dialect manifest")
    lib=opt.unpacked.resolve()/"usr/lib/igcc-lab"
    launch=opt.unpacked.resolve()/"usr/bin/igcc-lab-launch"
    need(digest(launch.read_bytes())==digest(suite.LAUNCH.read_bytes()),"client")
    tools={"gnu":run.qml.baseline(root,opt.plain.resolve()),"exp2":suite.CXX,"lab6":lib/"nested"}
    build,src=root/"build",root/"src"
    d=dict(format=1,inputs=inputs(),source=digest(raw),fixture=setup(src),client=digest(launch.read_bytes()),
           runtime={k.name:digest(k.read_bytes()) for k in lib.iterdir() if k.is_file()},
           compilers={k:run.qml.compiler(v) for k,v in tools.items()},runs={})
    for key in ("gnu","exp2","lab6"):
        live=key=="lab6"
        args=["cmake","-S",src,"-B",build,"-G","Ninja","-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
              "-DCMAKE_CXX_COMPILER="+str(suite.CXX if live else tools[key]),"-DCMAKE_C_COMPILER=/usr/bin/igcc",
              "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON","-DCMAKE_UNITY_BUILD=OFF","-DCMAKE_BUILD_TYPE="]
        if live:
            args+=["-DCMAKE_CXX_COMPILER_LAUNCHER="+str(launch)]
        suite.run(root,*args)
        row={}
        if live:
            route=["/usr/bin/python3","-IB",lib/"entry.py","edit",build,"--angles","--overlap"]
            with edits.builder(root,build,"checked",row,interactive_command=route) as step:
                step()
        else:
            suite.run(root,"cmake","--build",build,"--parallel","2")
        data=suite.collect(build)
        need(data==d.setdefault("products",data),"changed executable, dependency or object bytes")
        row["digest"]=edits.fingerprint(data)
        d["runs"][key]=row
        ev=row.get("report",{}).get("steps",[{}])[0]
        print(key,len(data["cases"]),ev.get("results",{}),ev.get("verified",0),flush=True)
        shutil.rmtree(build)
    return d


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for k in ("unpacked","plain","options","out"):
        p.add_argument(k,type=Path)
    o=p.parse_args()
    need(not o.out.exists(),"new output required")
    with TemporaryDirectory() as work:
        result=record(Path(work).resolve(),o)
    with o.out.open("xb") as f:
        f.write(gzip.compress(json.dumps(result,sort_keys=True,separators=(",",":")).encode(),mtime=0))
