#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Paired trials of four runtime policies in one instrumented GCC, with an independent reference."""
from argparse import ArgumentParser
from dataclasses import dataclass
import gzip
import json
from pathlib import Path
import re
from resource import RUSAGE_CHILDREN, getrusage
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

BASE = Path(__file__).resolve().parent
sys.path.insert(0,str(BASE/"pass_cost"))
from observe import ALL, Job, TOOL, compiler, digest, jobs, prefixes, require, tasks
from driver import ENV, TIMEOUT


@dataclass(frozen=True)
class Spec:
    env: str
    marker: str
    sides: tuple
    names: tuple
    unit: str
    script: Path

    def __post_init__(self):
        require(len(set(self.sides))==len(self.sides)==4 and self.sides[0]=="normal"
                and not {"count","exp2"}.intersection(self.sides), "trial labels")
        require(self.env.startswith("IGCC_EXPERIMENT_") and self.marker.startswith("igcc-"),"policy options")

    def order(self,i):
        # Every label in each position once, each ordered transition once per four rounds.
        return [self.sides[(i+j)%4] for j in (0,1,3,2)]

    def counters(self, data):
        pattern = re.compile(rb"^"+re.escape(self.marker.encode())+rb" ((?:[0-9]+ ){"
                             +str(len(self.names)-1).encode()+rb"}[0-9]+)\n", re.M)
        match, = pattern.findall(data)
        return dict(zip(self.names, map(int,match.split()),strict=True)), pattern.sub(b"", data)

    def identities(self):
        return {str(p.relative_to(BASE)):digest(p.read_bytes()) for p in
                (self.script,BASE/"trials.py",BASE/"pass_cost/observe.py",BASE/"resume/driver.py")}


def cpu():
    r = getrusage(RUSAGE_CHILDREN)
    return int((r.ru_utime+r.ru_stime)*1e9)


def invoke(spec,job,tool,label):
    job.reset()
    driver = TOOL if label=="exp2" else tool
    env = dict(ENV)
    if label!="exp2":
        env[spec.env] = label
    cmd=job.command(driver)
    usage=cpu()
    start=monotonic_ns()
    p=subprocess.run(cmd,cwd=job.cwd,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=TIMEOUT)
    wall=monotonic_ns()-start
    used=cpu()-usage
    require(not p.stdout and wall>0 and used>0, "stdout or clock error")
    counts,stderr=spec.counters(p.stderr) if label=="count" else (None,p.stderr)
    result=job.result(p.returncode,stderr,wall,cpu=used)
    require(not result.deps or b".gch" not in result.deps, "PCH in input")
    return result,counts


def show(name,rows,sides):
    for metric in ("wall","cpu"):
        base=[t["normal"][metric] for t in rows]
        parts=[]
        for s in sides[1:]:
            ratios=[t[s][metric]/b for t,b in zip(rows,base)]
            parts.append(f"{s} {median(ratios)-1:+.2%} ({sum(x<1 for x in ratios)}/{len(rows)})")
        print(name,metric,f"{median(base)/1e6:.1f} ms",*parts,flush=True)


def run(root,opt,spec):
    plan=dict(jobs(root,opt.archive,opt.qt,opt.cases))
    require(set(plan)==set(opt.cases),"missing input")
    report=dict(format=1,archive=prefixes.ARCHIVE_SHA,qt=tasks.PIN,compiler=compiler(opt.driver),
                reference=compiler(TOOL),unit=digest((opt.driver.parent/spec.unit).read_bytes()),
                inputs=spec.identities(),rounds=opt.rounds,jobs=1,cases={})
    for k,job in plan.items():
        print("compiling",k,flush=True)
        item=report["cases"][k]=dict(source=digest(job.source.read_bytes()),times=[],products={},
                    options=[str(x).replace(str(root),"<ROOT>") for x in job.flags])
        # Never persist local package or source paths in public artifacts.
        item["options"]=digest(b"\0".join(x.encode() for x in item["options"]))
        for i in range(-1,opt.rounds):
            row=dict(order=spec.order(i))
            for s in row["order"]:
                result,_=invoke(spec,job,opt.driver,s)
                result.success()
                require(not result.diagnostics,"unexpected warning during timing")
                row[s]=dict(wall=result.elapsed,cpu=result.detail["cpu"])
            if i>=0:
                item["times"].append(row)
        show(k,item["times"],spec.sides)
    # Check real .o and .d contents, warnings and counters after the screening.
    for k,job in plan.items():
        item=report["cases"][k]
        for s in (*spec.sides,"count","exp2"):
            result,counts=invoke(spec,job,opt.driver,s)
            result.success()
            if s=="normal":
                reference=result
            result.check(reference)
            if counts is not None:
                item["counters"]=counts
                print(k,"stats",*counts.values(),flush=True)
            item["products"][s]=result.signatures()
    return report


def save(output,report):
    raw=(json.dumps(report,sort_keys=True,separators=(",",":"))+"\n").encode()
    require(not re.search(rb"/(?:work|home|tmp|Users|Volumes)/|192\.168\.|ssh-ed25519",raw),"private path")
    with output.open("xb") as f:
        f.write(gzip.compress(raw,mtime=0))


def main(spec, default):
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("driver",type=Path)
    cli.add_argument("archive",type=Path)
    cli.add_argument("qt",type=Path)
    cli.add_argument("out",type=Path)
    cli.add_argument("--cases",nargs="+",choices=ALL,default=default)
    cli.add_argument("--rounds",type=int,choices=(4,8,12,16,20,24),default=8)
    opt=cli.parse_args()
    opt.driver=opt.driver.resolve(strict=True)
    require(not opt.out.exists() and len(opt.cases)==len(set(opt.cases)),"existing output or duplicate case")
    with TemporaryDirectory() as folder:
        result=run(Path(folder).resolve(),opt,spec)
    save(opt.out,result)
