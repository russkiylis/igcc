#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure the CPU and resident memory price of less frequent collections. One compiler at a time."""
from argparse import ArgumentParser
from dataclasses import replace
import gzip
import json
from pathlib import Path
import re
from statistics import median
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"pass_cost"))
from observe import TOOL, build, compiler, digest, jobs, parse, prefixes, require, run
from driver import ENV

# Run an isolated observer for each compile. ru_maxrss of RUSAGE_CHILDREN
# on Linux tracks the largest individual child (including cc1plus), in KiB.
HELPER = r"""
import json,resource,subprocess,sys,time
start=time.monotonic_ns()
r=subprocess.run(sys.argv[1:],stdin=subprocess.DEVNULL,capture_output=True,timeout=210)
elapsed=time.monotonic_ns()-start
usage=resource.getrusage(resource.RUSAGE_CHILDREN)
if r.stdout or r.returncode:
    sys.stderr.buffer.write(r.stdout+r.stderr)
    sys.exit(r.returncode or 1)
sys.stderr.buffer.write(r.stderr)
print(json.dumps(dict(wall=elapsed, cpu=round((usage.ru_utime+usage.ru_stime)*1e9),
                      rss=usage.ru_maxrss,minor=usage.ru_minflt,major=usage.ru_majflt)))
"""

POLICIES = {
    "base": (),
    "floor384": ("--param=ggc-min-heapsize=393216",),
    "floor512": ("--param=ggc-min-heapsize=524288",),
    "floor640": ("--param=ggc-min-heapsize=655360",),
    "grow140": ("--param=ggc-min-expand=140",),
    "grow180": ("--param=ggc-min-expand=180",)
}
KEYS=("settings","messagemanager","main","addkitoperation","lexer")


def defaults(engine):
    p=run([engine,"-Q","--help=params","-x","c++","-c","/dev/null","-o","/dev/null"],HERE)
    p.check_returncode()
    values=dict((k,int(v)) for k,v in re.findall(r"ggc-min-(heapsize|expand)=\s*(\d+)",p.stdout.decode()))
    require(set(values)=={"heapsize","expand"} and not p.stderr, (values,p.stderr))
    return values


def measure(job,engine,policy,plugin=None):
    flags=[*job.flags,*POLICIES[policy]]
    if plugin:
        flags.append("-fplugin="+str(plugin))
    task=replace(job,flags=flags)
    task.reset()
    proc=run([sys.executable,"-I","-B","-c",HELPER,*task.command(engine)],task.cwd)
    require(proc.returncode==0,proc.stderr[-800:])
    ctx=json.loads(proc.stdout)
    stderr=proc.stderr
    if plugin:
        stats,stderr=parse(stderr,False)
        ctx.update({k:stats[k] for k in ("span_ns","gc_ns","collections")})
        ctx["functions"]=stats["stages"]["function"]["count"]
    p=task.result(0,stderr,ctx["wall"]).success()
    require(not p.diagnostics and b".gch" not in p.deps,"warning or PCH")
    return dict(ctx,product=p.signatures())


def order(labels,i):
    # Alternate order within each pair of rounds. Rotate once per pair.
    j=(i//2)%len(labels)
    seq=list(labels[j:])+list(labels[:j])
    return seq[::-1] if i%2 else seq


def show(key,case,labels):
    for label in labels:
        rows=[row[label] for row in case["rounds"]]
        bench=case["probe"][label]
        ratio=median(row[label]["wall"]/row["base"]["wall"] for row in case["rounds"])
        print(key,label,f'{median(r["wall"] for r in rows)/1e9:.3f} s {ratio-1:+.2%}',
              f'{max(r["rss"] for r in rows)/1024:.1f} MiB',bench["collections"],"GC",
              round(bench["gc_ns"]/1e6),"ms",flush=True)


def scenario(root,opt):
    plugin=build(root)
    doc=dict(format=1,archive=prefixes.ARCHIVE_SHA,compiler=compiler(opt.engine),reference=compiler(TOOL),
             flags={label:POLICIES[label] for label in opt.policies},defaults=defaults(opt.engine),
             script=digest((HERE/"pressure.py").read_bytes()),observer=digest((HERE.parent/"pass_cost/events.cc").read_bytes()),
             library=digest(plugin.read_bytes()),cases={})
    print("defaults",doc["defaults"],flush=True)
    for key,job in jobs(root,opt.archive,None,opt.cases):
        case=doc["cases"][key]=dict(input=digest(job.source.read_bytes()),rounds=[],probe={})
        base=job.direct(TOOL).success()
        require(not base.diagnostics and b".gch" not in base.deps,"unexpected control")
        case["product"]=base.signatures()
        for i in range(opt.rounds):
            labels=order(opt.policies,i)
            row=dict(order=labels)
            for label in labels:
                x=measure(job,opt.engine,label)
                row[label]=x
                print(key,i+1,label,x["wall"]//1000000,"ms",x["rss"],"KiB",flush=True)
            case["rounds"].append(row)
        for label in opt.policies:
            case["probe"][label]=measure(job,opt.engine,label,plugin)
        show(key,case,opt.policies)
        require(all(row[label]["product"]==case["product"] for row in [*case["rounds"],case["probe"]]
                    for label in opt.policies),"unexpected product")
    require(set(doc["cases"])==set(opt.cases),"incomplete workload")
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for arg in ("archive","engine","out"):
        cli.add_argument(arg,type=Path)
    cli.add_argument("--cases",nargs="+",choices=KEYS,default=("settings",))
    cli.add_argument("--policies",nargs="+",choices=tuple(POLICIES),default=tuple(POLICIES))
    cli.add_argument("--rounds",type=int,choices=(1,2,4,6,8),default=2)
    opt=cli.parse_args()
    opt.engine=opt.engine.resolve(strict=True)
    require(not opt.out.exists() and len(set(opt.cases))==len(opt.cases) and opt.policies[0]=="base" and
            len(set(opt.policies))==len(opt.policies),"existing output, duplicate selection or missing control")
    with TemporaryDirectory() as tmp:
        result=scenario(Path(tmp).resolve(),opt)
    with opt.out.open("xb") as out:
        out.write(gzip.compress((json.dumps(result,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
