#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay the archived Qt compilation plan locally. Never execute a command from the database."""
from argparse import ArgumentParser
from collections import Counter
import json
import platform
from hashlib import sha256
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

import editor
from test_editor import reference
from editor import need

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"review"))
import qt_groups as qt


def prepare(root, git):
    rows,_,ids=qt.inputs()
    data,key=qt.extract(git,rows)
    need(key==qt.SOURCE_SHA and len(rows)==8691,"unexpected sources")
    # Use only the original source prefixes required for group selection.
    # Commands from generated files can still be planned but we never run
    # their generators here. No existing CMake directory is needed.
    for file,body in data.items():
        target=root/Path(file).relative_to(qt.WORK)
        need(target.resolve().is_relative_to(root) and not target.exists(),"invalid source")
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(body)
    build=root/"real-gcc"
    build.mkdir()
    for row in rows:
        for k in ("file","directory","command"):
            row[k]=row[k].replace(qt.WORK,str(root)+"/")
        if row["command"].startswith("/usr/bin/g++ "):
            row["command"]="/usr/bin/ig++ "+row["command"][len("/usr/bin/g++ "):]
        need(row["directory"]==str(build),"directory")
    db=build/"compile_commands.json"
    db.write_text(json.dumps(rows))
    return build,dict(ids,prefixes=key,entries=len(rows),staged=len(data))


def read(folder,select):
    start=monotonic_ns()
    rows=json.loads(editor.plan.regular(folder/"compile_commands.json",editor.plan.MAX_DB))
    loaded=monotonic_ns()
    tasks=select(rows,folder,{},3)
    end=monotonic_ns()
    return tasks,dict(wall=end-start,select=end-loaded,read=loaded-start)


def run(folder,selectors,n):
    reference=None
    history=[]
    for i in range(-1,n):
        keys=list(selectors)
        if i%4 in (1,2):
            keys.reverse()
        trial=dict(order=keys)
        for key in keys:
            tasks,trial[key]=read(folder,selectors[key])
            if reference is None:
                reference=tasks
                print("selected",len(reference),Counter(t.mode for t in tasks.values()),flush=True)
            need(reference==tasks and list(reference)==list(tasks),"different invocation or task")
            print(key,i,round(trial[key]["wall"]/1e9,3),flush=True)
        if i>=0:
            history.append(trial)
    return dict(modes=dict(Counter(t.mode for t in reference.values())),history=history)


def scripts():
    return {f:sha256((HERE/f).read_bytes()).hexdigest() for f in
            ("database.py","planner.py","editor.py","test_editor.py","../launch/routes.py",
             "../lab/plan.py","../experiments/focus/focus.py","../review/qt_groups.py")}


def verify(data):
    rows,_,ids=qt.inputs()
    need(data["format"]==1 and data["scripts"]==scripts(),"experiment identity")
    meta=data["input"]
    need(meta==dict(ids,prefixes=qt.SOURCE_SHA,entries=len(rows),staged=meta["staged"])
         and meta["staged"]==5599,"unexpected database")
    need(data["modes"]=={"literal":57,"qml":834,"single":3917},"selected modes")
    history=data["history"]
    need(len(history) in (4,8),"balance")
    for i,row in enumerate(history):
        sides=["ordinary","fast"]
        if i%4 in (1,2):
            sides.reverse()
        need(row["order"]==sides,"order")
        for key in sides:
            rec=row[key]
            need(min(rec.values())>0 and rec["wall"]==rec["read"]+rec["select"],"duration")
    for key in ("ordinary","fast"):
        print(key,"median seconds",round(median(x[key]["wall"] for x in history)/1e9,4))


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("git",nargs="?",type=Path)
    cli.add_argument("--rounds",type=int,choices=(4,8),default=4)
    mode=cli.add_mutually_exclusive_group()
    mode.add_argument("--verify",type=Path)
    mode.add_argument("--record",type=Path)
    o=cli.parse_args()
    if o.verify:
        verify(json.loads(o.verify.read_text()))
    else:
        need(o.git is not None,"provide pinned local repositories")
        with TemporaryDirectory() as tmp:
            base,meta=prepare(Path(tmp).resolve(),o.git)
            res=run(base,dict(ordinary=reference,fast=editor.select),o.rounds)
        res.update(format=1,input=meta,scripts=scripts(),
                   host=[platform.system(),platform.machine(),platform.python_version()])
        verify(res)
        if o.record:
            with o.record.open("x") as f:
                f.write(json.dumps(res,indent=2,sort_keys=True)+"\n")
