#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Weight lab4 preflight categories with archived Ninja intervals. Never run compilation commands."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parent/"tools")]
import qt_groups as qt
from qt_groups import require
import plan_report as view

CODES={"literal":"L","nested":"N","qml":"Q","single":"S","missing":"X","outside":"."}
RECORD=HERE/"qt-edit.json"
TOOLS=("tools/plan_report.py","lab/plan.py","launch/routes.py","review/qt_groups.py",
       "debug/runtime/planner.py","debug/runtime/editor.py","debug/runtime/session.py")


def scripts():
    return {k:sha256((HERE.parent/k).read_bytes()).hexdigest() for k in TOOLS}


def stage(root,rows):
    build=root/"real-gcc"
    build.mkdir()
    inputs=[]
    for original in rows:
        row=dict(original)
        for key in ("directory","command","file"):
            row[key]=row[key].replace(qt.WORK,str(root)+"/")
        require(row["directory"]==str(build) and Path(row["file"]).is_relative_to(root),"escaped path")
        inputs.append(row)
    (build/"compile_commands.json").write_text(json.dumps(inputs))
    return build,[view.assumed(r)[0] for r in inputs]


def selected(build,rows):
    tasks=view.planner.select(rows,build,{},3)
    return {task.output:task for task in tasks.values()}


def generate(git):
    rows,times,ids=qt.inputs()
    files,control=qt.extract(git,rows)
    require(control==qt.SOURCE_SHA and len(files)==5599,"changed Qt sources")
    with TemporaryDirectory() as folder:
        root=Path(folder).resolve()
        for src,data in files.items():
            dest=root/Path(src).relative_to(qt.WORK)
            require(dest.resolve().is_relative_to(root) and not dest.exists(),"source paths")
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(data)
        build,inputs=stage(root,rows)
        plan=view.inspect(build,{},3,True)
        tasks=selected(build,inputs)
        labels=[]
        for row in rows:
            task=tasks.get(row["output"])
            mode=task.mode if task else "outside"
            if mode=="single":
                try:
                    view.editor.boundary(view.plan.regular(task.path,view.plan.MAX_SOURCE,view.editor.LIMIT+1))
                except (OSError,ValueError):
                    mode="missing"
            labels.append(CODES[mode])
    return dict(format=1,plan=plan,inputs=ids,sources=control,scripts=scripts(),categories="".join(labels))


def check(data):
    rows,times,ids=qt.inputs()
    seq=data["categories"]
    require(data["format"]==1 and data["inputs"]==ids and data["scripts"]==scripts()
            and data["sources"]==qt.SOURCE_SHA,"inputs or reader")
    require(len(seq)==len(rows)==8691 and set(seq)<=set(CODES.values()),"unknown code or task")
    old=json.loads((HERE.parent/"editor/results/plan.json").read_text())
    plan=data["plan"]
    counts=Counter(seq)
    old_modes={k:v for k,v in plan["modes"].items() if v}
    require(plan["version"]==view.VERSION and plan["format"]==1 and plan["minimum"]==3
            and plan["simulate"] and not plan["blocked"] and not plan["ninja"]
            and plan["launcher"]=="unknown" and plan["rows"]==len(rows)
            and plan["candidates"]==len(seq)-counts["."] and plan["single_prefix"]==counts["S"]
            and plan["modes"]=={"literal":counts["L"],"nested":counts["N"],
                                "single":counts["S"]+counts["X"],"qml":counts["Q"]}
            and plan["shared"]==counts["L"]+counts["Q"]+counts["N"] and plan["groups"]==75
            and old_modes==old["modes"],"preflight totals")
    # Re-select in a totally empty source directory. The command-only
    # candidates and generated QML groups must still be found. The source
    # prefixes of ordinary C++ can only be rechecked with the Qt blobs.
    with TemporaryDirectory() as folder:
        build,inputs=stage(Path(folder).resolve(),rows)
        jobs=selected(build,inputs)
        bare=view.inspect(build,{},3,True)
    skipped=Counter(bare["skipped"])
    require(plan["changed"]==bare["changed"] and skipped.pop("unreadable")==counts["L"]+counts["N"]+
            counts["S"]+counts["X"],"missing sources or compiler mapping")
    skipped["missing_prefix"]=counts["X"]
    require(plan["skipped"]==dict(skipped) and counts["."]+counts["X"]==sum(skipped.values()),
            "fallback counts")
    for row,code in zip(rows,seq):
        job=jobs.get(row["output"])
        require(bool(job)==(code!=".") and bool(job and job.mode=="qml")==(code=="Q"),"command selection")

    total=qt.cost(range(len(rows)),rows,times)
    measured={}
    for name,label in CODES.items():
        selected_rows=[i for i,c in enumerate(seq) if c==label]
        measured[name]=qt.cost(selected_rows,rows,times)
    require(all(sum(record["ms"][side] for record in measured.values())==ms
                for side,ms in total["ms"].items()),"incomplete timing weights")
    for key,record in measured.items():
        print(key,record["commands"],"share of prior igcc task time",
              f'{100*record["ms"]["igcc"]/total["ms"]["igcc"]:.2f}%')
    return measured


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--git",type=Path)
    cli.add_argument("--record",action="store_true")
    opts=cli.parse_args()
    if opts.record:
        require(opts.git and not RECORD.exists(),"source trees required for a new record")
    if opts.git:
        doc=generate(opts.git.resolve())
        check(doc)
        if opts.record:
            with RECORD.open("x") as fp:
                json.dump(doc,fp,sort_keys=True,indent=2)
                fp.write("\n")
        require(doc==json.loads(RECORD.read_text()),"source check differs")
    else:
        check(json.loads(RECORD.read_text()))
