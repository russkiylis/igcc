#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare two separately linked, uninstrumented cc1plus builds before BOLT."""
from argparse import ArgumentParser
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from time_seen import HERE
from trials import ALL, TOOL, compiler, digest, jobs, prefixes, require, save, tasks
from driver import run
from trials import cpu

SIDES=("original","leaves")
CASES=tuple(k for k in ALL if k!="settings")


def driver(root,name,cc1plus):
    # Use two equal-length private prefixes containing only the compiler.
    # In particular, the native GCC build directory must not supply headers,
    # assembler or internal tools just because it contains cc1plus.
    subdir=root/name
    subdir.mkdir()
    image=cc1plus.resolve(strict=True)
    require(image.is_file() and os.access(image,os.X_OK),"compiler")
    (subdir/"cc1plus").symlink_to(image)
    script=subdir/"cxx"
    script.write_text('#!/bin/sh\nexec '+str(TOOL)+' -B"${0%/*}/" "$@"\n')
    script.chmod(0o700)
    result=run([script,"-print-prog-name=cc1plus"],root)
    result.check_returncode()
    require(Path(result.stdout.decode().strip()).resolve()==image,"wrong tool")
    return script


def order(i):
    return list(SIDES if i%4 in (0,3) else reversed(SIDES))


def show(key,item):
    rows=item["times"]
    for metric in ("wall","cpu"):
        a,b=[s+"_"+metric for s in SIDES]
        base=median(row[a] for row in rows)
        ratio=median(row[b]/row[a] for row in rows)
        wins=sum(row[b]<row[a] for row in rows)
        print(key,metric,f"{base/1e6:.1f} ms {ratio-1:+.2%}",wins,"/",len(rows),flush=True)


def collect(root,o):
    two={k:driver(root,str(i),image) for i,(k,image) in enumerate(zip(SIDES,(o.old,o.new)))}
    report=dict(format=1,jobs=1,rounds=o.rounds,script=digest(Path(__file__).read_bytes()),
                compiler={k:compiler(tool) for k,tool in {**two,"exp2":TOOL}.items()},
                sources=prefixes.ARCHIVE_SHA,qt=tasks.PIN,workload=digest((HERE.parent/"pass_cost/observe.py").read_bytes()),
                cases={})
    require(len({d["cc1plus"] for d in report["compiler"].values()})==3,"expected three compiler builds")
    data=dict(jobs(root,o.archive,o.qt,o.cases))
    require(set(data)==set(o.cases),"workload")
    for k,job in data.items():
        item=report["cases"][k]=dict(input=digest(job.source.read_bytes()),times=[],products={},
                     flags=digest(b"\0".join(v.replace(str(root),"<ROOT>").encode() for v in job.flags)))
        for i in range(-1,o.rounds):
            row=dict(order=order(i))
            for label in row["order"]:
                usage=cpu()
                result=job.direct(two[label]).success()
                used=cpu()-usage
                require(not result.diagnostics and b".gch" not in result.deps,"warning or PCH")
                row[label+"_wall"]=result.elapsed
                row[label+"_cpu"]=used
            if i>=0:
                item["times"].append(row)
        show(k,item)
    for k,job in data.items():
        for label,tool in {"exp2":TOOL,**two}.items():
            result=job.direct(tool).success()
            if label=="exp2":
                base=result
            result.check(base)
            report["cases"][k]["products"][label]=result.signatures()
    return report


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for k in ("old","new","archive","qt","out"):
        cli.add_argument(k,type=Path)
    cli.add_argument("--cases",nargs="+",choices=ALL,default=CASES)
    cli.add_argument("--rounds",type=int,choices=(4,8,12,16),default=8)
    opts=cli.parse_args()
    require(not opts.out.exists() and len(opts.cases)==len(set(opts.cases)),"existing output or duplicate job")
    with TemporaryDirectory() as folder:
        result=collect(Path(folder).resolve(),opts)
    save(opts.out,result)
