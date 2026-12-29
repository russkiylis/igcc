#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run real qmlcachegen output from a two-level subfolder. All project files stay private."""
from argparse import ArgumentParser
import json
from pathlib import Path
import shlex
import shutil
from statistics import median
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from edit_subfolders import eligible
HERE=Path(__file__).resolve().parent
NEXT=HERE.parents[1]
sys.path[:0]=[str(NEXT/"launch"),str(HERE.parent/"guarded")]
import edits
from edits import qml,query,require,digest
from time_qt import baseline,REFERENCE,compiler,input_id
from common import save

SIDES=("plain","default","lab4","extended")
ORDERS={"pilot":[("extended",)],"checked":[("checked",)],
        "balanced":[tuple(SIDES[(i+j)%4] for j in (0,1,3,2)) for i in range(4)]}
REL="views/blocks"
FILES=("bench_paths.py","edit_subfolders.py","staged.py","../../launch/edits.py","../guarded/common.py",
       "../guarded/time_qt.py",*("../qml/"+name for name in qml.SCRIPTS))
CHANGES=("Action.qml","Button.qml","Action.qml","Button.qml")
LIB="usr/lib/igcc-lab"
CLIENT="usr/bin/igcc-lab-launch"
COUNT=12


def scripts():
    return {key:input_id(HERE/key) for key in FILES}


def change(text,old,new):
    require(text.count(old)==1,"fixture changed")
    return text.replace(old,new)


def fixture(root,source):
    src,names=qml.fixture(root,source,COUNT)
    part=src/REL
    part.mkdir(parents=True)
    for name in names:
        (src/name).rename(part/name)
    cmake=src/"CMakeLists.txt"
    data=change(cmake.read_text(),'"*.qml"','"'+REL+'/*.qml"')
    cmake.write_text(change(data,"qt_policy(SET QTP0001 NEW)",
                            "qt_policy(SET QTP0001 NEW)\nqt_policy(SET QTP0004 NEW)"))
    test=src/"probe.cpp"
    test.write_text(change(test.read_text(),qml.RESOURCE,qml.RESOURCE+REL+"/"))
    return src,names


def configure(root,folder,tool,names,image):
    src=root/"src"
    params=["cmake","-S",src,"-B",folder,"-G","Ninja","-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
            "-DCMAKE_CXX_COMPILER="+str(tool),"-DCMAKE_CXX_FLAGS=-O0 -g","-DCMAKE_BUILD_TYPE=",
            "-DCMAKE_AUTOGEN_PARALLEL=2","-DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=mold",
            "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON","-DCMAKE_UNITY_BUILD=OFF"]
    if image:
        params.append("-DCMAKE_CXX_COMPILER_LAUNCHER="+str(image/CLIENT))
    query(root,*params)
    owners={}
    options={}
    labels={n[:-4]+"_qml.cpp":n for n in names}
    for row in json.loads((folder/"compile_commands.json").read_bytes()):
        path=Path(row["file"])
        target=row["output"]
        args=shlex.split(row["command"])
        require(row["directory"]==str(folder) and args[0]==str(tool) and "-g" in args and "-O0" in args and
                args[-4:]==["-o",target,"-c",str(path)] and
                all(x not in row["command"] for x in ("cmake_pch",".gch","/Unity/","-flto")) and
                not Path(target).is_absolute() and ".." not in Path(target).parts and target not in options
                and not (folder/target).exists(),"CMake options")
        options[target]=args[1:]
        if path.name in labels:
            require(eligible(path,folder,args[1:-4]) and not path.exists(),"expected nested generated files")
            owners[path]=labels[path.name]
    require(sorted(owners.values())==sorted(names) and len({p.parent for p in owners})==1,
            ("nested controls",len(owners),[Path(x).name for x in options][:5]))
    sig=digest(json.dumps(options,sort_keys=True).replace(str(root),"<ROOT>").encode())
    return sorted(options),owners,sig


def totals(r):
    times=[s["wall"] for s in r["steps"]]
    return times[0],sum(times[1:]),sum(times)+r["close_ns"]


def show(runs):
    for side in dict.fromkeys(row["side"] for row in runs):
        items=[totals(r) for r in runs if r["side"]==side]
        print(side,*(f"{median(c)/1e9:.4f}" for c in zip(*items,strict=True)))


def trial(root,opt):
    qml.ENV.update(QT_HASH_SEED="0",LC_ALL="C.UTF-8")
    plain=baseline(root,opt.plain)
    image=opt.release.resolve()
    src,names=fixture(root,opt.sources)
    part=src/REL
    original={k:(part/k).read_bytes() for k in set(CHANGES)}
    versions=[(k,edits.changes(k,original[k])[str(i//2+1)]) for i,k in enumerate(CHANGES)]
    doc=dict(format=1,mode=opt.mode,jobs=2,scripts=scripts(),names=names,client=input_id(image/CLIENT),
             runtime={k:input_id(image/LIB/(k+".py")) for k in ("planner","editor","session","routes")},
             compiler={k:compiler(tool) for k,tool in {"plain":plain,"exp2":REFERENCE,"lab4":image/LIB/"cxx"}.items()},
             changes=[(k,digest(data)) for k,data in versions],products=[],runs=[])
    folder=root/"build"
    for order in ORDERS[opt.mode]:
        for side in order:
            for k,raw in original.items():
                (part/k).write_bytes(raw)
            tool=plain if side=="plain" else REFERENCE
            active=side not in ("plain","default")
            targets,owners,opts=configure(root,folder,tool,names,image if active else None)
            require(doc.setdefault("options",opts)==opts,"different compilation commands")
            if side=="lab4":
                cmd=["/usr/bin/python3","-IB",image/LIB/"entry.py","edit",folder]
            else:
                cmd=["/usr/bin/python3","-IB",HERE/"staged.py",image/LIB,folder]
            run=dict(side=side,steps=[],close_ns=0)
            log=folder/".ninja_log"
            before=b""
            with edits.builder(root,folder,side,run,interactive_command=cmd) as step:
                for i,(k,data) in enumerate([("",b""),*versions]):
                    if i:
                        (part/k).write_bytes(data)
                    wall=step()
                    after=log.read_bytes()
                    ninja=edits.intervals(edits.recent(before,after),"probe")
                    before=after
                    with patch.object(qml,"RESOURCE",qml.RESOURCE+REL+"/"):
                        state=edits.inspect_qml(folder,part,names,owners,targets)
                    if not doc["runs"]:
                        doc["products"].append(state)
                    ref=doc["products"][i]
                    require(state==ref,("product mismatch",side,i,[x for x in ref if ref[x]!=state[x]]))
                    run["steps"].append(dict(wall=wall,ninja=ninja))
            if active:
                report=run["report"]["steps"]
                print("served",*(f"{s['served']}/{s['launched']}" for s in report),flush=True)
                if side!="lab4":
                    require(all(s["served"]==(1 if i else COUNT) for i,s in enumerate(report)),
                            ("unexpected fallback",[s["results"] for s in report]))
            print(side,*(f"{n/1e9:.3f}" for n in totals(run)),flush=True)
            doc["runs"].append(run)
            shutil.rmtree(folder)
    show(doc["runs"])
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for key in ("release","sources","plain","output"):
        cli.add_argument(key,type=Path)
    cli.add_argument("--mode",choices=ORDERS,required=True)
    args=cli.parse_args()
    require(not args.output.exists(),"existing report")
    with TemporaryDirectory() as d:
        result=trial(Path(d).resolve(),args)
    save(result,args.output)
