#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Use regular driver invocations for every comparison. No live compiler, PCH or object cache."""
from argparse import ArgumentParser
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"seen"))
from separate import TOOL, compiler, digest, driver, jobs, prefixes, require, run, save, tasks, cpu

SIDES=("exp2","previous","current","lab3")
SCREEN=("lexer","main","messagemanager","tasks")
HOLDOUT=("addkitoperation","findkeyoperation","getoperation","rmdeviceoperation","main-debug")
FILES=("build","time_plain.py","../layout/optimize","../layout/train","../seen/separate.py",
       "../pass_cost/observe.py","../resume/driver.py","../trials.py","../../tools/standard.cc")


def order(i):
    return [SIDES[(i+j)%4] for j in (0,1,3,2)]


def scripts():
    return {name:digest((HERE/name).read_bytes()) for name in FILES}


def stats(rows,old,new,metric="wall"):
    ratios=[r[new][metric]/r[old][metric] for r in rows]
    return median(ratios)-1,sum(u<1 for u in ratios)


def show(key,rows):
    fields=[]
    for old,new in (("exp2","previous"),("exp2","current"),("exp2","lab3"),("previous","current")):
        rel,wins=stats(rows,old,new)
        fields.append(f"{new}/{old} {rel:+.2%} ({wins}/{len(rows)})")
    print(key,*fields,flush=True)


def compare(root,o):
    path=run([TOOL,"-print-prog-name=cc1plus"],root)
    path.check_returncode()
    images=dict(exp2=Path(path.stdout.decode().strip()),previous=o.base/"previous/cc1plus",
                current=o.base/"current/cc1plus",lab3=o.lab/"usr/lib/igcc-lab/cc1plus")
    tools={k:driver(root,f"p{i}",images[k]) for i,k in enumerate(SIDES)}
    ids={k:compiler(v) for k,v in tools.items()}
    require(len({v["cc1plus"] for v in ids.values()})==4,"expected four different executables")
    for key,i in tools.items():
        for opt in ("-print-file-name=libstdc++.so","-print-prog-name=as"):
            a,b=[run([tool,opt],root) for tool in (i,TOOL)]
            require(not a.returncode and not b.returncode and a.stdout==b.stdout,"driver search changed")
    doc=dict(format=1,compiler=ids,jobs=1,scripts=scripts(),kind=o.kind,rounds=o.rounds,
             qt=tasks.PIN,archive=prefixes.ARCHIVE_SHA,inputs={},cases={})
    for name in ("original/cc1plus","fresh/cpp.fdata"):
        doc["inputs"][name]=digest((o.base/name).read_bytes())
    names=HOLDOUT if o.kind=="holdout" else SCREEN
    plan=dict(jobs(root,o.archive,o.qt,names))
    require(set(plan)==set(names),"missing input")
    for k in names:
        job=plan[k]
        case=doc["cases"][k]=dict(input=digest(job.source.read_bytes()),times=[],products={},
            flags=digest(b"\0".join(v.replace(str(root),"<ROOT>").encode() for v in job.flags)))
        for n in range(-1,o.rounds):
            row=dict(order=order(n))
            for side in row["order"]:
                start=cpu()
                result=job.direct(tools[side]).success()
                used=cpu()-start
                require(not result.diagnostics and b".gch" not in result.deps,"warning or PCH")
                row[side]=dict(wall=result.elapsed,cpu=used)
            if n>=0:
                case["times"].append(row)
        show(k,case["times"])
    # Compare byte streams in separate executions, including the unmodified command.
    for k in names:
        job=plan[k]
        control=job.direct(TOOL).success()
        p=doc["cases"][k]["products"]
        p["direct"]=control.signatures()
        for side in SIDES:
            trial=job.direct(tools[side]).success()
            trial.check(control)
            p[side]=trial.signatures()
    return doc


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    for arg in ("base","lab","archive","qt","report"):
        parser.add_argument(arg,type=Path)
    parser.add_argument("--kind",choices=("screen","holdout"),default="screen")
    parser.add_argument("--rounds",type=int,choices=(4,8,12),default=4)
    opts=parser.parse_args()
    require(not opts.report.exists(),"existing output")
    with TemporaryDirectory() as tmp:
        report=compare(Path(tmp).resolve(),opts)
    save(opts.report,report)
