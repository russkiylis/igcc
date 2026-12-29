#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile and run a small program that mixes four families and one retained source."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from stage_headers import LIB
from stage_headers import LAUNCH,CLIENT,sha,assemble,need
from assemble import HERE,NEXT
sys.path.insert(0,str(NEXT/"launch"))
import edits

EXE="choose"
TOOL=Path("/usr/bin/ig++")
FAMILIES=("literal","once","public","private")
NAMES=("a","large_component","final_item")
FLAGS=(("c++98","-O0","-g"),("gnu++11","-Og","-g0"),("c++14","-O2","-ggdb"),
       ("gnu++17","-O0","-gdwarf-4","-g1"),("c++20","-O0","-g2","-gdwarf-5"),
       ("gnu++23","-O0","-g"),("c++26","-O0","-g"),("gnu++20","-O0","-g3"))
CHANGES=("main", "public/a","public/large_component","private/a","private/final_item",
         "literal/a","once/large_component","once/final_item","main")
BANNER="// Copyright (C) "
DEFS='template<int V> struct Value { static int get() { return V; } };\n'


def setup(src):
    src.mkdir()
    inputs=[]
    targets=[]
    for family in FAMILIES:
        folder=src/family
        folder.mkdir()
        (folder/"base.h").write_text("#pragma once\n"+DEFS)
        for i,stem in enumerate(NAMES):
            key=family+"_"+stem
            suffix="_p.h" if family=="private" else ".h"
            h="base.h" if family=="literal" else stem+suffix
            banner=""
            if family in ("public","private"):
                banner=BANNER+("x"*(i+1))+"\n"
                guard=key.upper()+"_H"
                body=banner+f'#ifndef {guard}\n#define {guard}\n\n#include "base.h"\n'
                for other in NAMES:
                    macro=(family+"_"+other).upper()+"_H"
                    test="!defined" if other==stem else "defined"
                    body+=f'#if {test}({macro})\n#error stale guard\n#endif\n'
                (folder/h).write_text(body+"#endif\n")
            elif family=="once":
                (folder/h).write_text('#pragma once\n#include "base.h"\n\n')
            path=folder/(stem+".cpp")
            path.write_text(banner+f'#include "{h}"\nint {key}() {{return Value<1>::get();}}\n')
            targets.append(key)
            inputs.append(family+"/"+path.name)
    header=src/"entry.h"
    header.write_text("#pragma once\n"+"".join(f"int {key}();\n" for key in targets))
    body=" + ".join(s+"()" for s in targets)
    (src/"main.cpp").write_text('#include "entry.h"\nint main() {return '+body+' + 0;}\n')
    inputs.append("main.cpp")
    (src/"CMakeLists.txt").write_text("cmake_minimum_required(VERSION 3.20)\nproject(trials LANGUAGES CXX)\n"
        "add_executable("+EXE+" "+" ".join(inputs)+")\n")
    return inputs


def replace(path,a,b):
    data=path.read_bytes()
    need(data.count(a)==1,"expected one change")
    path.write_bytes(data.replace(a,b))


def sequence(src):
    n=12
    yield n
    for i,name in enumerate(CHANGES):
        path=src/(name+".cpp")
        if name=="main":
            before=0 if not i else 1
            replace(path,b" + %d;"%before,b" + %d;"%(before+1))
        else:
            replace(path,b"Value<1>",b"Value<2>")
        n+=1
        yield n


def app(root,src,folder,files,image,flags,side):
    args=["cmake","-S",src,"-B",folder,"-G","Ninja","-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
          "-DCMAKE_CXX_COMPILER="+str(TOOL),"-DCMAKE_CXX_FLAGS=-std="+" ".join(flags)]
    entry=None
    if side!="default":
        args+=["-DCMAKE_CXX_COMPILER_LAUNCHER="+str(image/LAUNCH)]
        entry=["/usr/bin/python3","-IB",image/LIB/"entry.py","edit",folder,"--keep",src/"main.cpp","--overlap"]
        if side!="ordinary":
            entry.append("--guards")
    config=subprocess.run(args,cwd=root,env=edits.qml.ENV,capture_output=True,timeout=60)
    need(config.returncode==0,("configuration",config.stderr[-500:]))
    targets=json.loads((folder/"compile_commands.json").read_text())
    names={Path(x["file"]).relative_to(src).as_posix():folder/x["output"] for x in targets}
    need(sorted(names)==sorted(files) and len(names)==len(targets)==13,"expected 13 sources")
    run=dict(side=side,close_ns=0,values=[])
    products=[]
    with edits.builder(root,folder,side,run,interactive_command=entry) as step:
        for i,expected in enumerate(sequence(src)):
            step()
            proc=subprocess.run([folder/EXE],cwd=root,env=edits.qml.ENV,capture_output=True,timeout=10)
            need(not proc.stdout and not proc.stderr and proc.returncode==expected,
                 ("bad program result",flags,side,i,expected,proc.returncode))
            run["values"].append(proc.returncode)
            states={key:sha(names[key]) for key in sorted(names)}
            states[EXE]=sha(folder/EXE)
            if i:
                changed={k for k in states if products[-1][k]!=states[k]}
                need(changed=={EXE,CHANGES[i-1]+".cpp"},("wrong rebuild",i,changed))
            products.append(states)
    if entry:
        steps=run["report"]["steps"]
        print(" ".join(flags),side,"initial",steps[0]["results"],
              "edits",dict(Counter(e["result"] for s in steps[1:] for e in s["events"])),flush=True)
        need(len(steps)==len(CHANGES)+1 and all(s["status"]==0 for s in steps),"session failure")
    shutil.rmtree(src)
    shutil.rmtree(folder)
    (root/"session.json").unlink(missing_ok=True)
    return run,products


def execute(root,image,full):
    runtime=assemble.hashes()
    need(sha(image/LAUNCH)==CLIENT and all(sha(image/LIB/k)==v for k,v in runtime.items()),"unmatched runtime")
    data=dict(format=1,full=full,version=assemble.VERSION,runtime=runtime,compiler=sha(image/LIB/"cc1plus"),
              client=CLIENT,runner=sha(Path(__file__)),builder=sha(Path(edits.__file__)),cases=[])
    for flags in FLAGS if full else (FLAGS[4],):
        case=dict(flags=flags,runs=[])
        for side in ("default","ordinary","trial","checked"):
            src=root/"src"
            files=setup(src)
            inputs={f.relative_to(src).as_posix():sha(f) for f in src.rglob("*") if f.is_file()}
            need(inputs==data.setdefault("inputs",inputs),"source changed")
            run,products=app(root,src,root/"b",files,image,flags,side)
            need(case.setdefault("products",products)==products,("objects",flags,side))
            case["runs"].append(run)
        data["cases"].append(case)
    return data


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for k in ("image","out"):
        cli.add_argument(k,type=Path)
    cli.add_argument("--full",action="store_true")
    args=cli.parse_args()
    need(not args.out.exists(),"existing report")
    with TemporaryDirectory() as d:
        result=execute(Path(d).resolve(),args.image.resolve(strict=True),args.full)
    data=(json.dumps(result,sort_keys=True,separators=(",",":"))+"\n").encode()
    need(not re.search(rb"/(work|tmp|home|Users|Volumes)/|ssh-ed25519|192\.168\.",data),"private output")
    with args.out.open("xb") as f:
        f.write(gzip.compress(data,mtime=0))
