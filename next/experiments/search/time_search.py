#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time different edits with and without a prepared prefix, charging startup to edit one."""
from argparse import ArgumentParser
from contextlib import ExitStack
import gzip
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import monotonic_ns

from reasons import HERE, LIVE, compiler, digest, focus, jobs, prefixes, require
from observe import TOOL

CASES={"messagemanager":(b'"writeFlashing"',b'"writeFlashing%d"'),
       "settings":(b'"Unknown key:"',b'"Unknown setting %d:"')}


def edit(data,key,index):
    before,after=CASES[key]
    require(data.count(before)==(2 if key=="settings" else 1),"source marker")
    return data.replace(before,after%index,1)


def series(job,tool,key,data,rounds,count):
    case=dict(input=digest(data),cut=job.cut,changes=[],sessions=[])
    edits=[edit(data,key,i) for i in range(1,count+1)]
    for raw in edits:
        require(focus.boundary(raw)==job.cut and raw[:job.cut]==data[:job.cut],"different prefix")
        case["changes"].append(digest(raw))
    for i in range(rounds):
        session=dict(order=["direct","prepared"][::1 if not i%2 else -1])
        for label in session["order"]:
            rows=session[label]=[]
            parent=None
            with ExitStack() as stack:
                for raw in edits:
                    job.write(raw)
                    setup=0
                    if label=="prepared" and parent is None:
                        begin=monotonic_ns()
                        parent=stack.enter_context(focus.SingleFile(job,tool))
                        history=parent.observe()
                        setup=monotonic_ns()-begin
                        require(not parent.prefix_diagnostics,"unexpected prefix diagnostic")
                        session["prefix"]=dict(inputs=history,rss_kib=parent.rss_kib,tokens=parent.tokens)
                    result=(parent.compile() if parent else job.direct(TOOL)).success()
                    require(not result.diagnostics and b".gch" not in result.deps,"diagnostic or PCH")
                    rows.append(dict(setup_ns=setup,compile_ns=result.elapsed,product=result.signatures()))
            session[label+"_ns"]=sum(r["setup_ns"]+r["compile_ns"] for r in rows)
            print(key,i+1,label,round(session[label+"_ns"]/1e9,3),flush=True)
        case["sessions"].append(session)
    job.write(data)
    # No mismatch is eligible as timing evidence.
    reference=[r["product"] for r in case["sessions"][0]["direct"]]
    require(len({p["obj"] for p in reference})==count,"the edits must change object code")
    for session in case["sessions"]:
        for label in ("direct","prepared"):
            require([r["product"] for r in session[label]]==reference,"different compiler output")
    summarize(key,case)
    return case


def summarize(key,item):
    direct,prepared=[median(s[k+"_ns"] for s in item["sessions"])/1e9 for k in ("direct","prepared")]
    setup=median(s["prepared"][0]["setup_ns"] for s in item["sessions"])/1e9
    print(key,len(item["sessions"]),"pairs",len(item["changes"]),"edits",
          f"{direct:.3f} {prepared:.3f} s ({direct/prepared:.3f}x), setup {setup:.3f} s",
          item["sessions"][0]["prefix"],flush=True)


def trial(root, opt):
    report=dict(format=1,script=digest(Path(__file__).read_bytes()),archive=prefixes.ARCHIVE_SHA,
                lab=compiler(LIVE),engine=compiler(opt.driver),release=compiler(TOOL),cases={})
    for key,job in jobs(root,opt.archive,None,[opt.case]):
        data=job.source.read_bytes()
        print("compile",key,"cut",job.cut,flush=True)
        report["cases"][key]=series(job,opt.driver,key,data,opt.rounds,opt.count)
    require(set(report["cases"])=={opt.case},"wrong selection")
    return report


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("driver",type=Path)
    cli.add_argument("out",type=Path)
    cli.add_argument("--case",choices=CASES,required=True)
    cli.add_argument("--rounds",type=int,choices=range(1,9),default=4)
    cli.add_argument("--count",type=int,choices=range(2,13),default=6)
    opt=cli.parse_args()
    require(not opt.out.exists(),"existing output")
    opt.driver=opt.driver.resolve(strict=True)
    with TemporaryDirectory() as tmp:
        doc=trial(Path(tmp).resolve(),opt)
    with opt.out.open("xb") as f:
        f.write(gzip.compress((json.dumps(doc,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
