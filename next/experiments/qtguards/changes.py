#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check actual executable results across link, macro and private-header changes."""
from argparse import ArgumentParser
from pathlib import Path
import os
import shutil
import subprocess
from tempfile import TemporaryDirectory

from bench_guards import HERE,LAUNCH,LIB,REFERENCE,build,compiler,edits,require,save,scripts,sha

NAMES=("main","left","right")
STEPS=("initial","body","redirect","body2","header","guard","observed","restore")
VALUES=(14,14,42,43,45,48,56,50)
CMAKE="""cmake_minimum_required(VERSION 3.20)
project(redirect LANGUAGES CXX)
add_executable(example main.cpp left.cpp right.cpp)
target_include_directories(example SYSTEM PRIVATE public-interface)
"""


def source(root,suffix):
    root.mkdir()
    for name,n in (("a",14),("b",42),("public-interface",55)):
        (root/name).mkdir()
        (root/name/"value.h").write_text(f"constexpr int selected={n};\n")
    a,b=(root/k/"api.h" for k in ("a","b"))
    a.write_text('#include "value.h"\n')
    os.link(a,b)
    link=root/"public-interface/api.h"
    link.symlink_to(a)
    (root/"CMakeLists.txt").write_text(CMAKE)

    def header(k,value,guard=None):
        macro=guard or k.upper()+"_H"
        (root/(k+suffix)).write_text(f"#ifndef {macro}\n#define {macro}\n\n#include <api.h>\n"
                                    f"constexpr int bonus={value};\n#endif\n")

    def body(n):
        (root/"main.cpp").write_text('#include "main'+suffix+'"\nint left(); int right();\n'
             f'int main(){{return selected+bonus+left()+right()+{n};}}\n')
    for k in NAMES:
        header(k,0)
        if k!="main":
            (root/(k+".cpp")).write_text('#include "'+k+suffix+'"\nint '+k+'(){return bonus;}\n')
    body(0)
    yield
    # Promote a branch before the include path switches.
    body(0)
    yield
    link.unlink()
    link.symlink_to(b)
    require(a.samefile(b) and link.samefile(a),"alias no longer shares an inode")
    body(0)
    yield
    body(1)
    yield
    header("main",2)
    yield
    header("main",5,"DIFFERENT_H")
    yield
    # The shared subtree now depends on the private guard. Never silently
    # reuse the result of preprocessing it for a different input.
    header("main",5)
    b.write_text('#include "value.h"\n#if defined(MAIN_H)\nconstexpr int delta=8;\n'
                 '#else\nconstexpr int delta=0;\n#endif\n')
    for k in NAMES:
        p=root/(k+suffix)
        p.write_text(p.read_text().replace(";\n#endif","+delta;\n#endif"))
    yield
    b.write_text('#include "value.h"\n')
    for k in NAMES:
        header(k,5 if k=="main" else 0)
    body(3)
    yield


def invoke(cmd,root,*,execute=False):
    proc=subprocess.run(cmd,cwd=root,env=edits.qml.ENV,capture_output=True,stdin=subprocess.DEVNULL,timeout=60)
    if execute:
        return proc.returncode
    require(proc.returncode==0,("command failed",proc.stdout[-250:],proc.stderr[-320:]))


def session(root,image,suffix,side,extra=()):
    src,folder=root/"src",root/"out"
    sequence=source(src,suffix)
    next(sequence)
    args=["cmake","-S",src,"-B",folder,"-G","Ninja","-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
          "-DCMAKE_CXX_COMPILER="+str(REFERENCE),"-DCMAKE_CXX_FLAGS=-g -std=c++20"]
    cmd=None
    if side!="default":
        args.append("-DCMAKE_CXX_COMPILER_LAUNCHER="+str(image/LAUNCH))
        cmd=["/usr/bin/python3","-IB",image/LIB/"entry.py","edit",folder,"--overlap",*extra]
    invoke(args,root)
    run=dict(side=side,values=[],products=[])
    with edits.builder(root,folder,side,run,interactive_command=cmd) as step:
        for i,name in enumerate(STEPS):
            if i:
                next(sequence)
            step()
            got=invoke([folder/"example"],folder,execute=True)
            require(got==VALUES[i],("wrong executable",side,suffix,name,got,VALUES[i]))
            run["values"].append(got)
            run["products"].append([sha(folder/"CMakeFiles/example.dir"/(k+".cpp.o")) for k in NAMES]
                                   +[sha(folder/"example")])
    require(not any(True for _ in sequence),"missing change")
    if cmd:
        steps=run["report"]["steps"]
        print(suffix,side,*[s["results"] for s in steps],flush=True)
        require(len(steps)==len(STEPS) and steps[0]["served"]==3 and steps[0]["groups"]==1 and
                all(s["status"]==0 and not s["results"].get("mismatch") for s in steps),"guarded session")
    shutil.rmtree(src)
    shutil.rmtree(folder)
    (root/"session.json").unlink(missing_ok=True)
    return run


def trial(folder,release,trial):
    image=folder/"trial"
    runtime=build(release,trial,image)
    return compare(folder,image,runtime)


def compare(folder,image,runtime,*,driver="nested",extra=()):
    doc=dict(format=1,scripts=scripts(),script=sha(Path(__file__)),compiler=compiler(image/LIB/driver),
             runtime=runtime,client=sha(image/LAUNCH),cases={})
    for suffix in (".h","_p.h"):
        baseline=None
        rows=[]
        for side in ("default","trial","checked"):
            run=session(folder,image,suffix,side,extra)
            products=run.pop("products")
            if baseline is None:
                baseline=products
            require(products==baseline,("output mismatch",side,suffix,
                    [[a==b for a,b in zip(x,y,strict=True)] for x,y in zip(products,baseline,strict=True)]))
            rows.append(run)
        doc["cases"][suffix]=dict(products=baseline,runs=rows)
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for key in ("release","trial","report"):
        p.add_argument(key,type=Path)
    opt=p.parse_args()
    require(not opt.report.exists(),"existing report")
    with TemporaryDirectory() as root:
        raw=trial(Path(root).resolve(),opt.release,opt.trial)
    save(raw,opt.report)
