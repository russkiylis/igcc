#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay a saved Qt CMake database with lab5. Never execute database commands."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
from importlib.util import module_from_spec,spec_from_file_location
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import assemble
from assemble import HERE, NEXT, need

sys.path[:0]=[str(NEXT/"review"),str(NEXT/"experiments/guarded")]
import qt_edit as old
import survey
from qt_groups import WORK, SRC, inputs, extract, cost, kind

RECORD=HERE/"results/coverage.json"
CATEGORIES="LNGQSX."


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def staged_planner(root):
    folder=root/"lib"
    assemble.render(folder)
    sys.path.insert(0,str(folder))
    spec=spec_from_file_location("expanded_planner",folder/"planner.py")
    reader=module_from_spec(spec)
    spec.loader.exec_module(reader)
    for name in ("routes","plan","gate","subdirs","notices"):
        need(digest(Path(sys.modules[name].__file__))==assemble.hashes()[name+".py"],
             "wrong runtime dependency")
    return reader


def stage(root,git,rows,seq):
    extra=[dict(file=r["file"][:-4]+"_p.cpp") for r,k in zip(rows,seq,strict=True)
           if k=="S" and r["file"].startswith(SRC)]
    files,signature=extract(git,rows+extra)
    need(signature==survey.SOURCE,"pinned Qt inputs")
    for key,text in files.items():
        p=root/Path(key).relative_to(WORK)
        need(p.resolve().is_relative_to(root) and not p.exists() and len(text)<=8193,"source fragment")
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(text)
    return old.stage(root,rows)


def classify(rows,tasks):
    from gate import Guarded
    by_output={v.output:v for v in tasks.values()}
    need(len(tasks)==len(by_output),"ambiguous output")
    labels=[]
    groups=defaultdict(list)
    for i,r in enumerate(rows):
        task=by_output.get(r["output"])
        mode=task.mode if task else "outside"
        if mode=="single":
            try:
                old.view.editor.boundary(old.view.plan.regular(task.path,old.view.plan.MAX_SOURCE,8193))
            except (OSError,ValueError):
                mode="missing"
        elif mode!="outside":
            groups[task.group].append(i)
        labels.append("G" if isinstance(task,Guarded) else old.CODES[mode])
    return dict(labels="".join(labels),groups=sorted(sorted(v) for v in groups.values()))


def read_tree(git,rows,seq):
    with TemporaryDirectory() as name:
        root=Path(name).resolve()
        planner=staged_planner(root)
        folder,commands=stage(root,git,rows,seq)
        prior=old.view.planner.select(commands,folder,{},3)
        profiles={"lab4":classify(rows,prior)}
        for flag in (False,True):
            tasks=planner.select(commands,folder,{},3,guards=flag)
            profiles["guards" if flag else "default"]=classify(rows,tasks)
        return profiles


def summary(data,rows,times):
    labels=data["labels"]
    groups=data["groups"]
    need(len(labels)==len(rows) and set(labels)<=set(CATEGORIES),"bad labels")
    need(all(len(g)>=3 and g==sorted(g) and len({labels[i] for i in g})==1 for g in groups),
         "small or inconsistent group")
    members=sorted(i for g in groups for i in g)
    need(members==[i for i,k in enumerate(labels) if k in "LNGQ"],"missing or overlapping group")
    need(all(kind(rows[i]["file"])==("qml-cache" if labels[i]=="Q" else "source")
             for i in members),"wrong category")
    total=cost(range(len(rows)),rows,times)["ms"]["igcc"]
    def metrics(ids):
        ms=cost(ids,rows,times)["ms"]["igcc"]
        return dict(count=len(ids),prior_task_ms=ms,share_percent=round(100*ms/total,3))
    return dict(total=metrics(members),groups=len(groups),
                kinds={k:metrics([i for i,x in enumerate(labels) if x==k]) for k in CATEGORIES})


def compare(profiles,rows,times,old_labels):
    totals={key:summary(p,rows,times) for key,p in profiles.items()}
    a,b,c=(profiles[k]["labels"] for k in ("lab4","default","guards"))
    need(a==old_labels,"lab4 drift")
    def moves(x,y):
        return Counter((u,v) for u,v in zip(x,y,strict=True) if u!=v)
    need(moves(a,b)=={(".","Q"):198},"unexpected QML changes")
    # Three previous literal matches compete with the eight-file QWidgets group.
    # One file joins that group and the two remaining files fall below the minimum.
    need(moves(b,c)=={("S","G"):629,("L","S"):2,("L","G"):1} and
         [Path(r["file"]).name for r,x,y in zip(rows,b,c,strict=True) if x=="L" and y!=x]
         ==["qlayout.cpp","qlayoutengine.cpp","qlayoutitem.cpp"],"overlapping groups")
    return totals


def verify(git=None,write=False):
    rows,times,ids=inputs()
    need(len(rows)==8691,"database")
    seq=json.loads(old.RECORD.read_bytes())["categories"]
    if write:
        need(git and not RECORD.exists(),"source required to create a new report")
    profiles=read_tree(git,rows,seq) if git else json.loads(RECORD.read_text())["profiles"]
    totals=compare(profiles,rows,times,seq)
    report=dict(format=1,inputs=ids,source=survey.SOURCE,lab4=digest(old.RECORD),
                runtime=assemble.hashes(),scripts={**old.scripts(),"coverage_qt.py":digest(Path(__file__))},
                profiles=profiles,summary=totals)
    if write:
        with RECORD.open("x") as f:
            json.dump(report,f,sort_keys=True,separators=(",",":"))
            f.write("\n")
    need(report==json.loads(RECORD.read_bytes()),"different survey")
    for k in ("lab4","default","guards"):
        row=totals[k]
        print(k,row["groups"],"groups,",row["total"]["count"],"tasks,",
              row["total"]["share_percent"],"% of earlier ig++ task time")
    return totals


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--git",type=Path)
    cli.add_argument("--write",action="store_true")
    o=cli.parse_args()
    verify(o.git,o.write)
