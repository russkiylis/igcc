#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Attribute time on the two Lua inputs once system-header directories are supported."""
from argparse import ArgumentParser
from collections import Counter
from dataclasses import replace
import gzip
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import monotonic_ns

from observe import HERE, TOOL, build, compiler, digest, focus, jobs, parse, prefixes, require, run
import sample

KEYS=("messagemanager","settings")
SCRIPTS=("events.cc","sample.cc","observe.py","sample.py","large.py")


def timed_report(job,base):
    # This report includes nested and cumulative clocks. Use it only on
    # unforked jobs and keep all reported values separate from measurements.
    probe=replace(job,flags=[*job.flags,"-ftime-report"]).direct(TOOL).success()
    values={}
    for line in probe.diagnostics.decode().splitlines():
        key,sep,data=line.partition(":")
        if not sep or not re.fullmatch(r"[A-Za-z0-9 _+.,&'()/-]{1,65}",key.strip()):
            continue
        text=re.sub(r"\(\s*\d+%\)","",data).split()
        times=[float(s) for s in text[:3] if re.fullmatch(r"\d+\.\d+",s)]
        if times:
            values[key.strip()]=round(times[-1]*1000)
    require({"TOTAL","phase parsing","phase lang. deferred","phase opt and generate","template instantiation"}<=values.keys()
            and not re.search(rb"(?:warning|error|note):",probe.diagnostics),("time report",probe.diagnostics[-260:]))
    require(probe.obj==base.obj and probe.deps==base.deps,"GCC time report changed output")
    return values


def split(job,base):
    job.reset()
    start=monotonic_ns()
    cc=run(job.command(TOOL,assembly=True),job.cwd)
    boundary=monotonic_ns()
    assembler=run([TOOL,"-c",job.asm,"-o",job.obj],job.cwd)
    end=monotonic_ns()
    require(not cc.returncode and not cc.stdout and not assembler.stdout,"split command")
    output=job.result(assembler.returncode,cc.stderr+assembler.stderr,end-start)
    output.check(base)
    return dict(compiler=boundary-start,assembler=end-boundary,bytes=job.asm.stat().st_size,
                product=output.signatures())


def inspect(job,engine,plugin,table,base,child):
    instrumented=replace(job,flags=[*job.flags,"-fplugin="+str(plugin)])
    meta={}
    if child:
        with focus.SingleFile(instrumented,engine) as p:
            require(not p.prefix_diagnostics,"prefix warnings")
            meta=dict(tokens=p.tokens,rss=p.rss_kib,setup_ns=p.setup_ns)
            result=p.compile().success()
            meta.update(compiler=result.detail["frontend_ns"],assembler=result.detail["assemble_ns"])
    else:
        result=instrumented.direct(engine).success()
    if plugin.name=="events.so":
        rec,result.diagnostics=parse(result.diagnostics,child)
    else:
        rec=sample.parse(result,child,table)
    result.check(base)
    return dict(rec,**meta,product=result.signatures())


def run_case(job,engine,tools,table,n):
    base=job.direct(TOOL).success()
    require(not base.diagnostics and b".gch" not in base.deps,"unexpected warning or PCH")
    result=dict(product=base.signatures(),input=digest(job.source.read_bytes()),cut=job.cut,
                total=base.elapsed,split=split(job,base),report=timed_report(job,base),events=[],series=[])
    print("split ms",result["split"]["compiler"]//1000000,result["split"]["assembler"]//1000000,
          "template ms",result["report"]["template instantiation"],flush=True)
    for j in range(n):
        for child in ((False,True) if not j%2 else (True,False)):
            if not j:
                e=inspect(job,engine,tools["events"],table,base,child)
                result["events"].append(e)
                print("resumed",child,"ms",[v["ns"]//1000000 for v in e["stages"].values()],
                      "functions",e["stages"]["function"]["count"],flush=True)
            result["series"].append(inspect(job,engine,tools["sample"],table,base,child))
    return result


def main(root,opt):
    tools={k:build(root,k) for k in ("events","sample")}
    cc=opt.engine.parent/"cc1plus"
    nm=run(["nm","-n","-S","-C","--defined-only",cc],root)
    nm.check_returncode()
    table=sample.Map(nm.stdout.decode())
    identity=compiler(opt.engine)
    require(identity["cc1plus"]==digest(cc.read_bytes()),"wrong symbol file")
    data=dict(format=1,engine=identity,reference=compiler(TOOL),source=prefixes.ARCHIVE_SHA,rounds=opt.rounds,
              plugins={k:digest(v.read_bytes()) for k,v in tools.items()},
              scripts={k:digest((HERE/k).read_bytes()) for k in SCRIPTS},cases={})
    for key,job in jobs(root,opt.archive,None,opt.cases):
        print("profile",key,flush=True)
        data["cases"][key]=run_case(job,opt.engine,tools,table,opt.rounds)
        sample.rank(key,data["cases"][key])
    return data


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("engine",type=Path)
    cli.add_argument("out",type=Path)
    cli.add_argument("--rounds",type=int,default=2,choices=(1,2,3,4))
    cli.add_argument("--cases",nargs="+",choices=KEYS,default=KEYS)
    opt=cli.parse_args()
    opt.engine=opt.engine.resolve(strict=True)
    require(not opt.out.exists() and len(set(opt.cases))==len(opt.cases),"unexpected inputs")
    with TemporaryDirectory() as tmp:
        report=main(Path(tmp).resolve(),opt)
    with opt.out.open("xb") as out:
        out.write(gzip.compress((json.dumps(report,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
