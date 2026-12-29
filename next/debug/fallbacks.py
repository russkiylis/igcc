#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check that PCH, split DWARF, LTO, side files and a system driver keep their own compilation."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from stage import VERSION, need
from debug_cases import edits, digest
from mixed import qml

DRIVERS={"current":"/usr/bin/ig++","system":"/usr/bin/g++-14"}
NAMES=("plain","pch","split","lto","temps","forced","copy1","copy2")
FILES={k:("same" if k.startswith("copy") else k)+".cpp" for k in NAMES}
EXTRA={"pch":("*.gch",),"split":("*.dwo",),"temps":("*.ii","*.s")}
VALUES=(1,7,15)
LAUNCH="/usr/bin/igcc-lab-launch"
CMAKE="""cmake_minimum_required(VERSION 3.20)
project(passthrough LANGUAGES CXX)
foreach(cfg plain pch split lto temps forced)
  add_executable(${cfg} ${cfg}.cpp)
  target_compile_options(${cfg} PRIVATE -O0)
endforeach()
add_executable(copy1 same.cpp)
add_executable(copy2 same.cpp)
target_precompile_headers(pch PRIVATE cached.h)
target_compile_definitions(pch PRIVATE EXPECT_PCH)
target_compile_options(split PRIVATE -g -gsplit-dwarf)
target_compile_options(lto PRIVATE -flto=1)
target_link_options(lto PRIVATE -flto=1 -fuse-ld=bfd)
target_compile_options(temps PRIVATE -save-temps=obj)
target_compile_options(forced PRIVATE -include ${CMAKE_CURRENT_SOURCE_DIR}/inject.h)
target_compile_definitions(forced PRIVATE EXPECT_FORCED)
"""
MAIN="""#include "shared.h"
#if defined(EXPECT_PCH)
constexpr int extra = from_pch;
#elif defined(EXPECT_FORCED)
constexpr int extra = injected;
#else
constexpr int extra = 0;
#endif
int main() { return base + extra + %d; }
"""


def run(folder,*args,status=0):
    p=subprocess.run(args,cwd=folder,env=qml.ENV,stdin=subprocess.DEVNULL,capture_output=True,timeout=90)
    need(p.returncode==status,(p.returncode,status,p.stdout[-350:],p.stderr[-350:]))
    return p.stdout


def expected(name,v):
    return 4+v+{"pch":8,"forced":16}.get(name,0)


def observe(folder,v):
    apps={}
    for name in NAMES:
        obj=folder/"CMakeFiles"/(name+".dir")/(FILES[name]+".o")
        exe=folder/name
        status=expected(name,v)
        run(folder,exe,status=status)
        dep=run(folder,"ninja","-t","deps",obj.relative_to(folder)).splitlines()
        need(b"(VALID)" in dep[0] and b"/shared.h" in b"\n".join(dep[1:]),"missing dependency")
        sides={}
        for suffix in EXTRA.get(name,()):
            path,=list(obj.parent.glob(suffix))
            need(path.stat().st_size>0,"empty side file")
            sides[suffix]=digest(path.read_bytes())
        data=obj.read_bytes()
        if name=="lto":
            need(b".gnu.lto_" in data,"missing LTO data")
        apps[name]=dict(status=status,obj=digest(data),exe=digest(exe.read_bytes()),
                        deps=digest(b"\n".join(dep[1:])),extra=sides)
    return apps


def product(apps,v):
    need(set(apps)==set(NAMES),"missing executable")
    for k,a in apps.items():
        need(a["status"]==expected(k,v) and set(a["extra"])==set(EXTRA.get(k,())),"side outputs")
        for h in (a["obj"],a["exe"],a["deps"],*a["extra"].values()):
            need(len(h)==64 and set(h)<=set("0123456789abcdef"),"bad digest")


def compare(direct,trial):
    for k in NAMES:
        a,b=direct[k],trial[k]
        # GCC embeds a generated random seed in LTO objects and may include
        # process-specific data in a PCH. Compare their uses, not those bytes.
        need(a["deps"]==b["deps"] and a["status"]==b["status"] and
             (k=="lto" or a["obj"]==b["obj"]) and (k=="pch" or a["extra"]==b["extra"])
             and a["exe"]==b["exe"],("mismatch",k))


def exercise(root,driver):
    root.mkdir()
    src,bld=root/"src",root/"out"
    src.mkdir()
    (src/"CMakeLists.txt").write_text(CMAKE)
    for name,line in (("cached","from_pch=8"),("inject","injected=16"),("shared","base=4")):
        (src/(name+".h")).write_text("#pragma once\nconstexpr int "+line+";\n")
    paths=[src/file for file in sorted(set(FILES.values()))]
    for path in paths:
        path.write_text(MAIN%VALUES[0])
    cmake=["cmake","-S",src,"-B",bld,"-G","Ninja","-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
           "-DCMAKE_CXX_COMPILER="+driver,"-DCMAKE_BUILD_TYPE=","-DCMAKE_UNITY_BUILD=OFF"]
    data=dict(version=run(root,driver,"-dumpfullversion").decode().strip(),direct=[],live=[])
    for side in ("direct","live"):
        if side=="live":
            run(root,"cmake","--build",bld,"--target","clean","--parallel","2")
            # Ninja clean does not own all compiler-generated side files.
            for p in (bld/"CMakeFiles").glob("*.dir/*"):
                if p.suffix in (".s",".ii",".dwo",".gch"):
                    p.unlink()
        run(root,*cmake,"-DCMAKE_CXX_COMPILER_LAUNCHER="+(LAUNCH if side=="live" else ""))
        with edits.builder(root,bld,"checked" if side=="live" else "default",data,
                           interactive_command=["igcc-lab","edit",bld,"--overlap"]) as step:
            for i,v in enumerate(VALUES):
                for path in paths:
                    path.write_text(MAIN%v)
                step()
                current=observe(bld,v)
                data[side].append(current)
                if side=="live":
                    compare(data["direct"][i],current)
    return data


def check(doc):
    need(doc["format"]==1 and doc["script"]==digest(Path(__file__).read_bytes()) and
         set(doc["runs"])==set(DRIVERS) and doc["client"] and len(doc["client"])==64,"fixture")
    for key,d in doc["runs"].items():
        t=d["report"]
        active=key=="current"
        need((d["version"]=="16.2.0" if active else d["version"].startswith("14."))
             and t["format"]==1 and t["version"]==VERSION and t["jobs"]==2 and t["mode"]=="edit"
             and t["check"] and t["overlap"] and t["interactive"] and 0<t["close_ns"]<=d["close_ns"],
             "driver or options")
        for a,b,v,s in zip(d["direct"],d["live"],VALUES,t["steps"],strict=True):
            product(a,v)
            product(b,v)
            compare(a,b)
            shared=int(active and v!=VALUES[0])
            need(s["status"]==0 and s["served"]==s["verified"]==shared and
                 s["direct"]==s["launched"]-shared and s["launched"]==len(NAMES)+int(v==VALUES[0]) and
                 s["candidates"]==s["groups"]==int(active) and
                 s["results"]==({"shared":1} if shared else {"initial build":1} if active else {}),
                 ("unexpected routing",key,v,s["launched"],s["candidates"],s["results"]))
        for k in NAMES:
            need(len({r[k]["exe"] for r in d["live"]})==len(VALUES),"stale executable")
    print("two drivers, eight CMake targets including two for one source, 48 paired executions")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    o=p.parse_args()
    need(not o.out.exists(),"existing report")
    qml.ENV.update(LC_ALL="C.UTF-8")
    with TemporaryDirectory() as temp:
        root=Path(temp).resolve()
        doc=dict(format=1,script=digest(Path(__file__).read_bytes()),client=digest(Path(LAUNCH).read_bytes()),
                 runs={name:exercise(root/name,driver) for name,driver in DRIVERS.items()})
    with o.out.open("xb") as f:
        f.write(gzip.compress((json.dumps(doc,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
    check(doc)
