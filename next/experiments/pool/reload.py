#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Try to catch stale objects after an edit shared by all four retained units."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import shlex
import subprocess
from tempfile import TemporaryDirectory

from time_pool import CXX, ENGINE, HERE, LAUNCH, digest, edits, idle, qml, require

PROJECT = """cmake_minimum_required(VERSION 3.20)
project(switches LANGUAGES C CXX)
add_executable(sum4 main.c a.cpp b.cpp c.cpp d.cpp)
"""
MAIN = """int a(void), b(void), c(void), d(void);
int main(void) {return a()+b()+c()+d();}
"""
KEYS = "abcd"
OPTIONS = ["-g","-O0"]
PLAN = ["start","a","b","c","d","a","all","d","c","b","a","warning","fixed","db","d"]
EXPECTED = [10,11,12,13,14,15,35,36,37,38,39,40,41,42,43]


def sources(root):
    (root/"CMakeLists.txt").write_text(PROJECT)
    (root/"main.c").write_text(MAIN)
    (root/"common.h").write_text("constexpr int delta = 1;\n")
    for k in KEYS:
        (root/("value_"+k+".h")).write_text('#include "common.h"\n')
        edit(root,k,0)


def edit(root,k,value,warning=False):
    path = root/(k+".cpp")
    path.write_text('#include "value_'+k+'.h"\n'+('#warning intentional-test\n' if warning else '')+
                    f'extern "C" int {k}() {{ return delta*{1+KEYS.index(k)} + {value}; }}\n')


def launch(cmd,folder):
    return subprocess.run(cmd,cwd=folder,capture_output=True,env=qml.ENV,timeout=60,check=True)


def fresh(folder,k,row):
    command = shlex.split(row["command"])
    target = row["output"]
    require(row["directory"]==str(folder) and command==[str(CXX),*OPTIONS,"-o",target,"-c",row["file"]],
            "unrecognized flags")
    # Compile freshly, bypassing both Ninja and the launcher. Preserve the
    # project's outputs while comparing against the independently created one.
    ref = folder/("direct-"+k+".o")
    require(not ref.exists(),"stale reference")
    result = launch([str(CXX),*OPTIONS,"-o",ref,"-c",row["file"]],folder)
    raw = ref.read_bytes()
    require(raw and raw==(folder/target).read_bytes(),"stale object "+k)
    ref.unlink()
    deps = launch(["ninja","-t","deps",target],folder).stdout
    require(b"(VALID)" in deps and b"/common.h\n" in deps and
            ("/value_"+k+".h\n").encode() in deps,"lost dependency")
    return dict(obj=digest(raw),deps=digest(deps.split(b"\n",1)[1]),warn=bool(result.stderr))


def exercise(root,program):
    folder = root/"build"
    sources(root)
    launch(["cmake","-S",root,"-B",folder,"-G","Ninja","-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
            "-DCMAKE_C_COMPILER=/usr/bin/igcc","-DCMAKE_CXX_COMPILER="+str(CXX),
            "-DCMAKE_CXX_FLAGS="+" ".join(OPTIONS),"-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON",
            "-DCMAKE_UNITY_BUILD=OFF","-DCMAKE_CXX_COMPILER_LAUNCHER="+str(LAUNCH)],root)
    db = folder/"compile_commands.json"
    rows = {Path(r["file"]).stem:r for r in json.loads(db.read_bytes()) if r["file"].endswith(".cpp")}
    require(set(rows)==set(KEYS),"wrong commands")
    cmd = [program,"2",folder,"--overlap"]
    doc = dict(format=1,script=digest(Path(__file__).read_bytes()),program=digest(program.read_bytes()),
               engine=qml.compiler(ENGINE/"cxx"),control=qml.compiler(CXX),
               launcher=digest(LAUNCH.read_bytes()),plan=PLAN,steps=[])
    values = dict.fromkeys(KEYS,0)
    with edits.builder(root,folder,"checked",doc,interactive_command=cmd) as build:
        for i,task in enumerate(PLAN):
            if task=="all":
                (root/"common.h").write_text("constexpr int delta = 3;\n")
            elif task!="start":
                if task=="db":
                    db.write_bytes(db.read_bytes()+b"\n")
                k = task if task in KEYS else "a"
                values[k] += 1
                edit(root,k,values[k],task=="warning")
            elapsed = build()
            result = subprocess.run([folder/"sum4"],cwd=folder,capture_output=True,timeout=10,env=qml.ENV)
            require(result.returncode==EXPECTED[i] and not result.stdout and not result.stderr,
                    ("wrong linked result",task,result.returncode))
            products = {k:fresh(folder,k,rows[k]) for k in KEYS}
            doc["steps"].append(dict(ns=elapsed,objects=products,value=result.returncode,pss=idle()))
            print(i,task,result.returncode,flush=True)
    require(idle()==dict(count=0,pss_kib=0),"resident parser after EOF")
    return doc


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("program",type=Path)
    cli.add_argument("report",type=Path)
    o = cli.parse_args()
    require(not o.report.exists() and o.program.read_bytes()==(HERE/"pool.py").read_bytes(),"test input")
    with TemporaryDirectory() as temp:
        data = exercise(Path(temp).resolve(),o.program.resolve())
    print([s["results"] for s in data["report"]["steps"]])
    with o.report.open("xb") as f:
        f.write(gzip.compress(json.dumps(data,sort_keys=True,separators=(",",":")).encode(),mtime=0))
