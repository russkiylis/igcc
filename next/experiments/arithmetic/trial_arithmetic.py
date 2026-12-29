#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the subtraction under default and wrapping signed arithmetic."""
from argparse import ArgumentParser
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from change import (TOOL,Snapshot,candidates,condition,transform,build,traces,inputs,generate,
                    base,sites,require,digest,correct)


def measure(temp,j,plugin,items):
    initial=j.source.read_bytes()
    first=j.direct(TOOL).success()
    session=Snapshot(temp,j,plugin,initial)
    try:
        start,info=session.initial()
        start.check(first)
        trace=traces(temp)
        _,_,picks=candidates(session)
        d=dict(before=first.signatures(),source=digest(initial),sites=[])
        for e,index in picks:
            if items and e.line not in items:
                continue
            print(j.source.name,e.line,condition(trace,session,e),flush=True)
            row=correct.sample(session,trace,j.source.name,e,index,initial,first,False)
            marker=temp/"subtraction"
            row["collapse"]=marker.exists()
            if marker.exists():
                require(marker.read_text()=="integer-call-compare\n","unexpected marker")
                marker.unlink()
            print("rewrite",row["collapse"],flush=True)
            d["sites"].append(row)
        session.parent.close()
        return d
    except BaseException:
        session.parent.close(force=True)
        raise
    finally:
        j.write(initial)


def execute(root,opt):
    binary=build(root,generate())
    doc=dict(format=1,mode=opt.mode,inputs=inputs(),compiler=sites.compiler(TOOL),
             plugin=digest(binary.read_bytes()),archive=sites.prefixes.ARCHIVE_SHA,
             tasks=sites.tasks.PIN,cases={})
    names=sites.NAMES if opt.mode=="qt" else ("getoperation",)
    for name,j in sites.jobs(root,opt.archive,opt.task,names):
        for flag in (["","-fwrapv"] if opt.mode=="offset" else [""]):
            with TemporaryDirectory(dir=root) as tmp:
                extra=["-O0","-g0"]+([flag] if flag else [])
                actual=replace(j,flags=[*j.flags,*extra])
                item=measure(Path(tmp),actual,binary,{137} if opt.mode=="offset" else set())
                item.update(options=sites.options(actual,root),extra=extra)
                doc["cases"][name+flag]=item
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("mode",choices=("offset","qt"))
    for arg in ("archive","task","out"):
        cli.add_argument(arg,type=Path)
    opts=cli.parse_args()
    require(not opts.out.exists(),"new output")
    with TemporaryDirectory() as temp:
        result=execute(Path(temp).resolve(),opts)
    sites.save(opts.out,result)
