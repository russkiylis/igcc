#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Do early assembler bytes reduce latency per actual C++ edit?"""
from argparse import ArgumentParser
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory

from pipeline import HERE, SingleFile, compile_one, need
sys.path.insert(0,str(HERE.parent/"depth"))
from timing_depth import (data, compiler, digest, jobs, prefixes, save, signature, tasks, TOOL)
from trials import cpu

CASES=("main","main-debug","getoperation","tasks","addkitoperation")
SIDES=("serial","stream")
FILES=("pipeline.py","time_overlap.py","../depth/timing_depth.py","../focus/focus.py",
       "../resume/driver.py","../pass_cost/observe.py","../focus/qt_tasks.py","../focus/timing_focus.py")


def order(i):
    return list(SIDES if i%4 in (0,3) else reversed(SIDES))


def run_one(parent,method,gap):
    before=cpu()
    p=parent.compile() if method=="serial" else compile_one(parent,gap)
    ticks=cpu()-before
    p.success()
    need(not p.diagnostics and b".gch" not in p.deps,"warning or PCH")
    return dict(ns=p.elapsed,child_cpu=ticks,product=p.signatures(),**p.detail)


def summary(k,times):
    def ms(method,name):
        return median(t[method][name] for t in times)/1e6
    a,b=(ms(m,"ns") for m in SIDES)
    x,y=(ms(m,"assemble_ns") for m in SIDES)
    fed=median(t["stream"]["early_bytes"]/t["stream"]["bytes"] for t in times)
    ratio=median(t["stream"]["ns"]/t["serial"]["ns"] for t in times)
    print(f"{k} {a:.2f} -> {b:.2f} ms ({ratio-1:+.2%}), after cc1plus {x:.2f} -> {y:.2f} ms,"
          f" {fed:.0%} bytes sent early",flush=True)


def experiment(root,options):
    engine=options.engine
    doc=dict(format=1,engine=compiler(engine),reference=compiler(TOOL),archive=prefixes.ARCHIVE_SHA,
             qt=tasks.PIN,gap_ms=options.gap_ms,rounds=options.rounds,
             scripts={p:digest((HERE/p).read_bytes()) for p in FILES},cases={})
    plan=dict(jobs(root,options.archive,options.qt,options.cases))
    need(set(plan)==set(options.cases),"missing input")
    controls={}
    for name in options.cases:
        job=plan[name]
        raw=job.source.read_bytes()
        _,bodies=data(name,raw)
        indices=[i%5+1 for i in range(options.rounds)]
        rows=[]
        item=doc["cases"][name]=dict(flags=signature(job,root),cut=job.cut,rows=rows,
                                      sources=[digest(b) for b in bodies],controls=[])
        job.write(raw)
        with SingleFile(job,engine) as parent:
            item.update(setup=parent.setup_ns,prefix=parent.asm_offset,tokens=parent.tokens)
            for i,index in enumerate([0,*indices],start=-1):
                job.write(bodies[index])
                row=dict(order=order(i),index=index)
                for side in row["order"]:
                    row[side]=run_one(parent,side,options.gap_ms/1000)
                if i<0:
                    item["warmup"]=row
                else:
                    rows.append(row)
        summary(name,rows)
        controls[name]=bodies
        job.write(raw)
    for name,bodies in controls.items():
        job=plan[name]
        case=doc["cases"][name]
        for index,source in enumerate(bodies[:options.rounds+1]):
            job.write(source)
            standard=job.direct(TOOL).success()
            need(not standard.diagnostics,"reference warning")
            wanted=standard.signatures()
            case["controls"].append(wanted)
            for r in [case["warmup"],*case["rows"]]:
                if r["index"]==index:
                    for side in SIDES:
                        trial=r[side]["product"]
                        need(wanted==trial,(name,index,side,[a for a in wanted if wanted[a]!=trial[a]]))
        job.write(bodies[0])
        print(name,"matched",len(case["controls"]),"references",flush=True)
    return doc


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    for a in ("engine","archive","qt","out"):
        parser.add_argument(a,type=Path)
    parser.add_argument("--rounds",type=int,choices=(2,4,8,12),default=4)
    parser.add_argument("--gap-ms",type=int,choices=(1,2,4,8,16),default=4)
    parser.add_argument("--cases",choices=CASES,nargs="+",default=CASES)
    opts=parser.parse_args()
    need(not opts.out.exists() and len(set(opts.cases))==len(opts.cases),"output or case")
    opts.engine=opts.engine.resolve(strict=True)
    with TemporaryDirectory() as tmp:
        d=experiment(Path(tmp).resolve(),opts)
    save(opts.out,d)
