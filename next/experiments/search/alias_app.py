#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Drive the lab2 CMake session on a three-file example with one switched system header."""
from argparse import ArgumentParser, Namespace
import gzip
import json
import os
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory

from changes import TOOL, LIVE, compiler, digest, focus, require
from driver import ENV
from session import Index, Slots, step

CMAKE="""cmake_minimum_required(VERSION 3.20)
project(select_header LANGUAGES CXX)
add_executable(test_path main.cpp left.cpp right.cpp)
target_include_directories(test_path SYSTEM PRIVATE public-interface)
"""
BODY=b'#include "common.h"\nint main(){return number;}\n'
CLIENT=Path("/usr/bin/igcc-lab-launch")


def query(args,root):
    p=subprocess.run(args,cwd=root,env=ENV,timeout=90,capture_output=True,stdin=subprocess.DEVNULL)
    require(not p.returncode,("command",p.stdout[-270:],p.stderr[-200:]))


def one(root,engine,check):
    root.mkdir()
    folder=root/"build"
    for part,n in (("a",14),("b",42),("public-interface",55)):
        (root/part).mkdir()
        (root/part/"value.h").write_text(f"constexpr int number={n};\n")
    (root/"a/api.h").write_text('#include "value.h"\n')
    os.link(root/"a/api.h",root/"b/api.h")
    link=root/"public-interface/api.h"
    link.symlink_to(root/"a/api.h")
    (root/"common.h").write_text("#include <api.h>\n")
    (root/"CMakeLists.txt").write_text(CMAKE)
    main=root/"main.cpp"
    main.write_bytes(BODY)
    for stem in ("left","right"):
        (root/(stem+".cpp")).write_text('#include "common.h"\nint '+stem+'(){return 0;}\n')
    query(["cmake","-S",root,"-B",folder,"-G","Ninja","-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
           "-DCMAKE_CXX_COMPILER="+str(TOOL),"-DCMAKE_CXX_COMPILER_LAUNCHER="+str(CLIENT)],root)
    def value():
        return subprocess.run([folder/"test_path"],env=ENV,cwd=root,timeout=10,stdin=subprocess.DEVNULL).returncode
    opts=Namespace(verbose=True,jobs=1,target=[],check=check)
    endpoint=root/"session"
    slots=Slots(root,1,engine)
    index=Index(folder,ENV,3)
    try:
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as sock:
            sock.bind(str(endpoint))
            sock.listen(2)
            start=step(folder,sock,endpoint,slots,opts,False,index,False)
            require(start["status"]==0 and start["served"]==3 and value()==14,("initial build",start["results"]))
            link.unlink()
            link.symlink_to(root/"b/api.h")
            main.write_bytes(BODY+b"\n")
            second=step(folder,sock,endpoint,slots,opts,True,index,False)
            seen=value()
    finally:
        slots.close()
    query(["cmake","--build",folder,"--clean-first","-j1"],root)
    actual=value()
    require(actual==42,"ordinary compiler")
    print("checked",check,"program returned",seen,"direct",actual,"second",second["results"],flush=True)
    return dict(initial=14,actual=actual,observed=seen,check=check,
                route=second["results"],status=second["status"],served=start["served"])


def main():
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("tool",type=Path)
    cli.add_argument("out",type=Path)
    opt=cli.parse_args()
    require(not opt.out.exists(),"existing report")
    candidate=opt.tool.resolve(strict=True)
    doc=dict(format=1,script=digest(Path(__file__).read_bytes()),client=digest(CLIENT.read_bytes()),
             original=compiler(LIVE),resolved=compiler(candidate),cases={})
    with TemporaryDirectory() as tmp:
        for label,engine in (("original",LIVE.parent),("resolved",candidate.parent)):
            for check in (False,True):
                k=label+("-check" if check else "")
                row=doc["cases"][k]=one(Path(tmp).resolve()/k,engine,check)
                if label=="original":
                    require(row["observed"]==(42 if check else 14) and row["status"]==int(check)
                            and row["route"]=={("mismatch" if check else "shared"):1},("control",row))
                else:
                    require(row["observed"]==42 and row["status"]==0
                            and row["route"]=={"changed search":1},("reused stale object",row))
    with opt.out.open("xb") as f:
        f.write(gzip.compress((json.dumps(doc,sort_keys=True)+"\n").encode(),mtime=0))


if __name__=="__main__":
    main()
