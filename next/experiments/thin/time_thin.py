#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare two archive tools with and without member copies in Qt Creator's private sdktool build."""
from argparse import ArgumentParser
import gzip
import json
import os
from pathlib import Path
import shlex
import shutil
from statistics import median
from tempfile import TemporaryDirectory

import check_members as reader
from check_members import SIDES, MODULE, LIBRARY, TOOLS, digest, qml, query, require
from timing_ar import CXX, LAUNCH, edits, extract, outputs, prefixes, totals

ORDERS={"screen":(SIDES,),
        "balanced":tuple(tuple(SIDES[(i+j)%4] for i in (0,1,3,2)) for j in range(4))}
SETUP='include(igcc-thin.cmake)\nif(TRY_THIN)\n  igcc_local_thin_archive(sdktoolLib)\nendif()\n'


def scripts():
    return {p.name:digest(p.read_bytes()) for p in (Path(__file__),MODULE,Path(reader.__file__),
            Path(reader.prior.__file__),Path(edits.__file__))}


def configure(root,src,folder,side,profile):
    ar,ranlib=TOOLS[side.removesuffix("-thin")]
    using_thin=side.endswith("-thin")
    flags=["-DCMAKE_BUILD_TYPE=Debug","-DCMAKE_CXX_FLAGS=-O0","-DCMAKE_CXX_FLAGS_DEBUG=-g"] if (
        profile=="debug") else ["-DCMAKE_BUILD_TYPE=","-DCMAKE_CXX_FLAGS=-O0 -g0"]
    require(not folder.exists(),"existing tree")
    query(root,"cmake","-G","Ninja","-S",src,"-B",folder,"-DCMAKE_CXX_COMPILER="+str(CXX),
          *flags,"-DCMAKE_AUTOGEN_PARALLEL=2","-DCMAKE_UNITY_BUILD=OFF","-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON",
          "-DWITH_CCACHE_SUPPORT=OFF","-DWITH_SCCACHE_SUPPORT=OFF","-DQT_DIR=/usr/lib/x86_64-linux-gnu/cmake/Qt6",
          "-DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=mold","-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
          "-DCMAKE_CXX_COMPILER_LAUNCHER="+str(LAUNCH),"-DCMAKE_AR:FILEPATH="+ar,
          "-DCMAKE_RANLIB:FILEPATH="+ranlib,"-DTRY_THIN:BOOL="+("ON" if using_thin else "OFF"))
    rows=json.loads((folder/"compile_commands.json").read_text())
    commands={}
    for unit in rows:
        tool,*args=shlex.split(unit["command"])
        require(tool==str(CXX) and unit["directory"]==str(folder),"wrong driver")
        require("-O0" in args and [s for s in args if s.startswith("-g")]==["-g" if profile=="debug" else "-g0"]
                and not any(x in unit["command"] for x in (".gch","cmake_pch","Unity/")),"flags")
        commands[unit["output"]]=args
    targets=sorted(commands)
    require(len(targets)==len(rows)==25 and not any((folder/t).exists() for t in targets),"dirty tree")
    members=reader.settings(folder,targets,side)
    opts=digest(json.dumps(commands,sort_keys=True).replace(str(root),"<ROOT>").encode())
    return targets,members,opts


def run(root,args):
    qml.ENV.update(QT_HASH_SEED="0",LC_ALL="C.UTF-8")
    src=extract(root,args.input)
    (src/MODULE.name).write_bytes(MODULE.read_bytes())
    cmake=src/"CMakeLists.txt"
    cmake.write_bytes(cmake.read_bytes()+b"\n"+SETUP.encode())
    originals={k:(src/k).read_bytes() for k in edits.EDITS}
    plan=[(k,change,data) for k,buf in originals.items() for change,data in edits.changes(k,buf).items()]
    tools={k:[dict(version=query(root,cmd,"--version").splitlines()[0],
                   binary=digest(Path(cmd).read_bytes())) for cmd in pair] for k,pair in TOOLS.items()}
    doc=dict(format=1,jobs=2,mode=args.mode,profile=args.profile,source=prefixes.ARCHIVE_SHA,tools=tools,
             engine=qml.compiler(Path("/usr/lib/igcc-lab/cxx")),reference=qml.compiler(CXX),
             client=digest(LAUNCH.read_bytes()),scripts=scripts(),rules=digest(cmake.read_bytes()),
             original={k:digest(b) for k,b in originals.items()},
             edits=[dict(file=k,change=change,source=digest(data)) for k,change,data in plan],
             products=[],runs=[])
    for group in ORDERS[args.mode]:
        for side in group:
            folder=root/"build"
            for k,body in originals.items():
                (src/k).write_bytes(body)
                os.utime(src/k,(edits.EPOCH,edits.EPOCH))
            targets,members,opts=configure(root,src,folder,side,args.profile)
            require(doc.setdefault("options",opts)==opts and doc.setdefault("members",members)==members,
                    "different C++ commands or members")
            row=dict(side=side,steps=[])
            log=folder/".ninja_log"
            last=log.read_bytes() if log.exists() else b""
            previous=None
            cmd=["igcc-lab","edit",folder,"--overlap"]
            with edits.builder(root,folder,"live",row,interactive_command=cmd) as step:
                for i,(name,_,data) in enumerate([("","",b""),*plan]):
                    if i:
                        (src/name).write_bytes(data)
                    ns=step()
                    current=log.read_bytes()
                    interval=edits.intervals(edits.recent(last,current),"sdktool")
                    last=current
                    edges=interval["edges"]
                    require(edges["link"]==edges["archive"]==1 and edges["compile"]==(1 if i else 25),
                            "wrong build graph")
                    product=outputs(folder,targets)
                    raw=product.pop("archives")
                    require(set(raw)=={LIBRARY},"unexpected library")
                    member_hash=reader.check(folder,members,side.endswith("-thin"))
                    # A thin directory can stay byte-identical as its objects
                    # change. Compare the referenced bytes on every step.
                    product["archives"]={LIBRARY:member_hash}
                    if i:
                        edits.product_change(previous,product,name)
                        change=[k for k in members if k.endswith("/"+name+".o")]
                        require(len(change)==1 and doc["edits"][i-1].setdefault("changed",change)==change,
                                "incorrect edited member")
                    previous=product
                    if not doc["runs"]:
                        doc["products"].append(product)
                    require(doc["products"][i]==product,("changed application",side,i))
                    row["steps"].append(dict(ns=ns,products=edits.fingerprint(product),archive=raw[LIBRARY],
                                             size=(folder/LIBRARY).stat().st_size,ninja=interval))
            for i,step in enumerate(row["report"]["steps"]):
                require(step["served"]==(1 if i else 17) and step["reused"]>0 and
                        sum(e.get("overlap",False) for e in step["events"])==int(i>0),
                        ("wrong route",i,step["results"]))
            doc["runs"].append(row)
            print(side,"clean/edits/archive/link",*[round(v,4) for v in totals(row)],
                  "bytes",row["steps"][0]["size"],flush=True)
            shutil.rmtree(folder)
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("input",type=Path)
    cli.add_argument("output",type=Path)
    cli.add_argument("--mode",choices=ORDERS,default="screen")
    cli.add_argument("--profile",choices=("debug","lean"),default="debug")
    args=cli.parse_args()
    require(not args.output.exists(),"existing output")
    with TemporaryDirectory() as tmp:
        data=run(Path(tmp).resolve(),args)
    with args.output.open("xb") as f:
        f.write(gzip.compress((json.dumps(data,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
    for side in SIDES:
        rows=[totals(row) for row in data["runs"] if row["side"]==side]
        print(side,"median",*[round(median(x),4) for x in zip(*rows)])
