#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Rebuild all mapped comparisons, including the ones the proposed filter would decline."""
from argparse import ArgumentParser
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from observe_bounds import (TOOL,Job,Snapshot,sites,digest,require,build,source,inputs,execute,
                            micro,traces,candidates,transform,condition)

MODES=("small","qt","large")


def sample(session,ledger,name,e,index,original,ref,simulate):
    j=session.job
    updated=transform(original,e)
    j.write(updated)
    direct=j.direct(TOOL).success()
    desc=condition(ledger,session,e)
    row=dict(line=e.line,column=e.column,kind=e.kind,index=index,changed=digest(updated),
             ordinary=direct.signatures(),condition=desc,reference_ns=direct.elapsed)
    if direct.diagnostics or direct.obj==ref.obj:
        row["status"]="ordinary declined"
        return row
    # Diagnostic trial deliberately bypasses the filter, but never publishes a candidate.
    candidate,info=session.rebuild(updated)
    row.update(candidate=candidate.signatures(),ns=info["ns"],through=info["through"])
    same=candidate.signatures()==direct.signatures()
    row["status"]="same" if same else "different"
    if simulate:
        row["return_codes"]=[execute(j,p) for p in (ref,direct,candidate)]
    row["accepted"]=not desc["decline"] and same
    print(name,e.line,desc.get("early"),desc.get("late"),desc.get("inferred"),
          row["status"],"filtered" if desc["decline"] else "open",row.get("return_codes",""),flush=True)
    return row


def trial(folder,name,j,plugin,root,simulate=False):
    original=j.source.read_bytes()
    session=Snapshot(folder,j,plugin,original)
    j.write(original)
    ref=j.direct(TOOL).success()
    try:
        first,info=session.initial()
        first.check(ref)
        scanned,typed,picks=candidates(session)
        registry=traces(folder)
        d=dict(source=digest(original),options=sites.options(j,root),base=ref.signatures(),
               ns=ref.elapsed,functions=info["functions"],scanned=scanned,typed=typed,sites=[])
        print(name,"locations",len(picks),flush=True)
        if simulate and not picks:
            print("early",dict(registry),"locations",dict(session.events),flush=True)
        for e,index in picks:
            d["sites"].append(sample(session,registry,name,e,index,original,ref,simulate))
        session.parent.close()
        return d
    except BaseException:
        session.parent.close(force=True)
        raise
    finally:
        j.write(original)


def run_tests(root,opt):
    binary=build(root,source())
    doc=dict(format=1,mode=opt.mode,compiler=sites.compiler(TOOL),inputs=inputs(),
             archive=sites.prefixes.ARCHIVE_SHA,tasks=sites.tasks.PIN,
             plugin=digest(binary.read_bytes()),cases={})
    if opt.mode=="small":
        for name,data in micro().items():
            with TemporaryDirectory(dir=root) as tmp:
                folder=Path(tmp)
                j=Job(folder,folder/"test.cpp",folder,["-std=c++20","-O0","-g0"],0)
                j.write(data)
                doc["cases"][name]=trial(folder,name,j,binary,root,True)
    else:
        names=sites.NAMES if opt.mode=="qt" else ("settings",)
        for name,j in sites.jobs(root,opt.archive,opt.task,names):
            with TemporaryDirectory(dir=root) as tmp:
                j=replace(j,flags=[*j.flags,"-O0","-g0"])
                doc["cases"][name]=trial(Path(tmp),name,j,binary,root)
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("mode",choices=MODES)
    for arg in ("archive","task","out"):
        cli.add_argument(arg,type=Path)
    opts=cli.parse_args()
    require(not opts.out.exists(),"new result file")
    with TemporaryDirectory() as temp:
        result=run_tests(Path(temp).resolve(),opts)
    sites.save(opts.out,result)
