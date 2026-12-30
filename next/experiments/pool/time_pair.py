#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile two real Qt controls with either one or two concurrent compile commands."""
from argparse import ArgumentParser, Namespace
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"qtguards"))
import bench_guards as b
from bench_guards import base, compiler, digest, edits, REFERENCE, require, save
import time_pool as pool

FILES = (b.BUSY,b.PROGRESS)
TARGETS = {k:"CMakeFiles/controls.dir/"+k+".o" for k in FILES}
# (Ninja compile pool depth, minimum number of sources per group)
VARIANTS = {"serial":(1,3),"pair1":(1,2),"parallel":(2,3),"pair2":(2,2)}
KEYS = tuple(VARIANTS)
ORDERS = {"screen":[KEYS], "check":[("pair1","pair2")],
          "balanced":[tuple(KEYS[(i+j)%4] for j in (0,1,3,2)) for i in range(4)]}
SNAPSHOT = ("time_pair.py", "time_pool.py","../guarded/time_qt.py","../guarded/qt_inputs.py",
            "../qtguards/bench_guards.py","../../launch/edits.py","../guarded/common.py")


def scripts():
    return {k:digest((HERE/k).read_bytes()) for k in SNAPSHOT}


def generate(folder, src, flags, depth):
    # Use an identical launcher and -j2 throughout. Only the capacity of
    # Ninja's compile pool and the minimum requested group size change.
    (src/"CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.20)\nproject(controls LANGUAGES CXX)\n"
        f"set_property(GLOBAL PROPERTY JOB_POOLS units={depth})\n"
        "set(CMAKE_JOB_POOL_COMPILE units)\n"
        "add_library(controls STATIC "+" ".join(FILES)+")\n")
    require(not folder.exists(),"clean configuration required")
    cmd = ["cmake","-S",src,"-B",folder,"-G","Ninja","-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
           "-DCMAKE_CXX_COMPILER="+str(REFERENCE),"-DCMAKE_CXX_FLAGS="+" ".join(flags),
           "-DCMAKE_CXX_COMPILER_LAUNCHER="+str(pool.LAUNCH),
           "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON","-DCMAKE_UNITY_BUILD=OFF"]
    subprocess.run(cmd,cwd=folder.parent,check=True,env=edits.qml.ENV,timeout=60,stdout=subprocess.DEVNULL)
    rows = json.loads((folder/"compile_commands.json").read_bytes())
    require(len(rows)==len(FILES) and {s["output"] for s in rows}==set(TARGETS.values()),"task count")
    for r in rows:
        path = Path(r["file"])
        require(r["directory"]==str(folder) and path.parent==src and TARGETS[path.name]==r["output"]
                and shlex.split(r["command"])==[str(REFERENCE),*flags,"-o",r["output"],"-c",str(path)],
                "different options")
    require((folder/"build.ninja").read_text().count("pool = units")==2
            and f"pool units\n  depth = {depth}\n" in (folder/"CMakeFiles/rules.ninja").read_text(),
            "pool definition")


def snapshot(folder):
    report = b.snapshot(folder,TARGETS)
    for key,target in TARGETS.items():
        lines = subprocess.check_output(["ninja","-t","deps",target],env=edits.qml.ENV,
                                        cwd=folder,timeout=20).splitlines()
        deps = [s.strip() for s in lines[1:] if s.strip()]
        require(b"(VALID)" in lines[0] and deps and all(b".gch" not in s for s in deps),"dependencies")
        report[key+".d"] = digest(b"\n".join(deps))
    return report


def intervals(log, name):
    intervals = {}
    for line in log.splitlines():
        if line.startswith(b"#"):
            continue
        a,b,_,target,_ = line.split(b"\t")
        key = target.decode()
        require(key not in intervals and 0<=int(a)<int(b),"Ninja timestamps")
        intervals[key] = (int(a),int(b))
    files = [TARGETS[name]] if name else list(TARGETS.values())
    require(set(intervals)==set(files)|{"libcontrols.a"},"unexpected Ninja edges")
    return [intervals[f] for f in files]+[intervals["libcontrols.a"]]


def trial(root,opt):
    edits.qml.ENV.update(QT_HASH_SEED="0",LC_ALL="C.UTF-8")
    doc = dict(format=1,jobs=2,mode=opt.mode,scripts=scripts(),reference=compiler(REFERENCE),
               editor=compiler(pool.ENGINE/"guarded"),client=digest(pool.LAUNCH.read_bytes()),
               qt={},products=[],runs=[],
               runtime={k:digest((pool.ENGINE/k).read_bytes())
                        for k in ("editor.py","session.py","gate.py","planner.py","guarded")})
    jobs = base.setup(root,Namespace(source=opt.source,private=opt.private,mode="full",profile="debug"),doc["qt"])
    doc["qt"].pop("jobs")  # setup() is serial. Ninja concurrency is recorded on the run.
    flags = list(jobs[0].flags)
    require(all(list(j.flags)==flags for j in jobs),"flag difference")
    doc["options"] = digest(b"\0".join(x.replace(str(root),"<ROOT>").encode() for x in flags))
    src = root/"inputs"
    original, changes = b.sequence(src)
    # One changed expression per input. Restore the originals before each run.
    changes = [changes[0],changes[2]]
    doc["changes"] = [[k,digest(raw)] for k,raw in changes]
    folder = root/"build"
    for order in ORDERS[opt.mode]:
        for side in order:
            depth, minimum = VARIANTS[side]
            for name,raw in original.items():
                (src/name).write_bytes(raw)
            generate(folder,src,flags,depth)
            row = dict(side=side,steps=[])
            cmd = ["igcc-lab","edit",folder,"--guards","--overlap","--minimum",str(minimum)]
            last = b""
            mode = "checked" if opt.mode=="check" else "live"
            with edits.builder(root,folder,mode,row,interactive_command=cmd) as step:
                for i,(name,data) in enumerate([("",b""),*changes]):
                    if i:
                        (src/name).write_bytes(data)
                    wall = step()
                    mem = pool.idle()
                    current = (folder/".ninja_log").read_bytes()
                    observed = intervals(edits.recent(last,current),name)
                    last = current
                    p = snapshot(folder)
                    if not doc["runs"]:
                        doc["products"].append(p)
                    require(p==doc["products"][i], ("changed product",side,i))
                    if i:
                        require({k for k,v in p.items() if v!=doc["products"][i-1][k]}=={name,b.ARCHIVE},
                                "unexpected edit")
                    row["steps"].append(dict(ns=wall,ninja=observed,products=edits.fingerprint(p),idle=mem))
            require(not any(x["status"] or x["results"].get("mismatch") for x in row["report"]["steps"]),
                    "failed session")
            require(pool.idle()["count"]==0,"left a compiler running")
            doc["runs"].append(row)
            print(side,*[round(n/1e9,3) for n in pool.totals(row)],
                  [s["results"] for s in row["report"]["steps"]],flush=True)
            shutil.rmtree(folder)
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for k in ("source","private","out"):
        p.add_argument(k,type=Path)
    p.add_argument("--mode",choices=ORDERS,required=True)
    args=p.parse_args()
    require(not args.out.exists(),"existing entry")
    with TemporaryDirectory() as temp:
        save(trial(Path(temp).resolve(),args),args.out)
