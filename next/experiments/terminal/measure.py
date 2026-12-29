#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Combine the nine terminal-node exclusions with a regular PGO + BOLT C++ compiler."""
from argparse import ArgumentParser
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"plain"))
from time_plain import (TOOL,SCREEN,HOLDOUT,compiler,cpu,digest,driver,jobs,prefixes,require,
                        run,save,stats,tasks)
SIDES=("gnu","exp2","previous","leaves")
SETS={"screen":SCREEN,"holdout":HOLDOUT,"optimized":("main","messagemanager","tasks","lexer")}
FILES=("measure.py","../plain/time_plain.py","../layout/optimize","../seen/build",
       "../seen/visit.py","../seen/terminal.inc","../specializations/trial.mk","../seen/separate.py",
       "../pass_cost/observe.py","../resume/driver.py","../trials.py")


def order(i):
    return [SIDES[(i+j)%4] for j in (0,1,3,2)]


def scripts():
    return {k:digest((HERE/k).read_bytes()) for k in FILES}


def compare(key,rows,pairs=(("gnu","exp2"),("exp2","previous"),("previous","leaves"),("exp2","leaves"))):
    ratios=[]
    for x,y in pairs:
        rel,wins=stats(rows,x,y)
        cpu_rel,_=stats(rows,x,y,"cpu")
        ratios.append(f"{y}/{x} {rel:+.2%} cpu {cpu_rel:+.2%} {wins}/{len(rows)}")
    print(key,*ratios,flush=True)


def measure(root,o):
    q=run([TOOL,"-print-prog-name=cc1plus"],root)
    q.check_returncode()
    images=dict(gnu=o.gnu/"cc1plus",exp2=Path(q.stdout.decode().strip()),
                previous=o.base/"previous/cc1plus",leaves=o.leaf/"bolt/cc1plus")
    inputs={"gnu":o.gnu/"cc1plus","original":o.base/"original/cc1plus","trial":o.leaf/"cc1plus",
            "unit":o.leaf/"cp-gimplify.cc","fdata":o.fdata}
    return four(root,o,images,inputs,order,compare,scripts)


def four(root,o,images,inputs,rotation,report,files):
    """Time four private compiler images with a shared GCC driver and workload."""
    sides=tuple(images)
    require(len(sides)==4 and set(rotation(0))==set(sides),"expected four variants")
    tools={k:driver(root,"a"+str(i),images[k]) for i,k in enumerate(sides)}
    identifiers={k:compiler(v) for k,v in tools.items()}
    require(len({x["cc1plus"] for x in identifiers.values()})==4,"expected four images")
    for flag in ("-print-prog-name=as","-print-file-name=libstdc++.so","-print-prog-name=ld"):
        control=run([TOOL,flag],root)
        control.check_returncode()
        for t in tools.values():
            v=run([t,flag],root)
            require(not v.returncode and v.stdout==control.stdout,"unexpected auxiliary tool")
    doc=dict(format=1,kind=o.kind,rounds=o.rounds,compiler=identifiers,jobs=1,qt=tasks.PIN,
             archive=prefixes.ARCHIVE_SHA,scripts=files(),cases={},
             inputs={k:digest(p.read_bytes()) for k,p in inputs.items()})
    names=SETS[o.kind]
    plan=dict(jobs(root,o.archive,o.qt,names))
    require(set(plan)==set(names),"workload")
    for name in names:
        job=plan[name]
        flags=digest(b"\0".join(x.replace(str(root),"<ROOT>").encode() for x in job.flags))
        extra=[]
        if o.kind=="optimized":
            extra=["-O2"]
            job.flags.extend(extra)
        item=doc["cases"][name]=dict(input=digest(job.source.read_bytes()),flags=flags,
                                     extra=extra,times=[],products={})
        for i in range(-1,o.rounds):
            row={"order":rotation(i)}
            for side in row["order"]:
                start=cpu()
                result=job.direct(tools[side]).success()
                used=cpu()-start
                require(not result.diagnostics and b".gch" not in result.deps,"warning or PCH")
                row[side]=dict(wall=result.elapsed,cpu=used)
            if i>=0:
                item["times"].append(row)
        report(name,item["times"])
    for name,job in plan.items():
        ref=job.direct(TOOL).success()
        products=doc["cases"][name]["products"]
        products["direct"]=ref.signatures()
        for k in sides:
            result=job.direct(tools[k]).success()
            result.check(ref)
            products[k]=result.signatures()
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for name in ("gnu","base","leaf","fdata","archive","qt","output"):
        p.add_argument(name,type=Path)
    p.add_argument("--kind",choices=SETS,required=True)
    p.add_argument("--rounds",choices=(4,8,12),default=8,type=int)
    opts=p.parse_args()
    require(not opts.output.exists(),"existing report")
    with TemporaryDirectory() as d:
        data=measure(Path(d).resolve(),opts)
    save(opts.output,data)
