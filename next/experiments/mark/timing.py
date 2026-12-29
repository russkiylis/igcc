#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Try an optional recent-pointer index in the same GCC executable. Timing before hit verification."""
from argparse import ArgumentParser
import json
import gzip
from pathlib import Path
import re
from statistics import median
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"heap"))
import pressure as p
from creator import group, unpack
from pressure import ENV, TOOL, compiler, digest, measure, prefixes, require

MODES=("off","small","medium","large")
CAPACITY={"small":1024,"medium":8192,"large":65536}
KEY="IGCC_EXPERIMENT_MARK"
CASES=("action","core","utils","qtcprocess","settings","qt")
SCRIPTS=("mark.py","table.inc","mark.mk","build","timing.py")


def order(i):
    return [MODES[(i+j)%4] for j in (0,1,3,2)]


def ratios(key,item):
    for mode in MODES:
        wall=[r[mode]["wall"]/r["off"]["wall"] for r in item["runs"]]
        cpu=[r[mode]["cpu"]/r["off"]["cpu"] for r in item["runs"]]
        probe=item["probe"][mode]
        cols=item.get("checks",{}).get(mode,{}).get("counts",[])
        total=sum(c["all"] for c in cols)
        hits=sum(c["hits"] for c in cols)
        print(key,mode,f"wall {median(wall)-1:+.2%} cpu {median(cpu)-1:+.2%}",
              probe["collections"],"GC",probe["gc_ns"]//10**6,"ms",hits,"/",total,flush=True)


def confirm(job,mode,engine,expected):
    ENV[KEY]="check-"+mode
    product=job.direct(engine).success()
    pattern=re.compile(rb"^igcc-mark ([0-9]+) ([0-9]+) ([0-9]+)\n",re.M)
    data=[dict(size=int(n),all=int(a),hits=int(h)) for n,a,h in pattern.findall(product.diagnostics)]
    product.diagnostics=pattern.sub(b"",product.diagnostics)
    product.check(expected)
    require(all(v["size"]==CAPACITY[mode] and v["all"]>=v["hits"]>=0 for v in data),"lookup counts")
    return dict(product=product.signatures(),counts=data)


def main(root,opt):
    plugin=p.build(root)
    unpack(root,opt.archive)
    family,info=group(root,"lua")
    doc=dict(format=1,source=info,archive=prefixes.ARCHIVE_SHA,engine=compiler(opt.engine),reference=compiler(TOOL),
             scripts={n:digest((HERE/n).read_bytes()) for n in SCRIPTS},profile=digest(plugin.read_bytes()),
             unit=digest((opt.engine.parent/"ggc-page.cc").read_bytes()),helper=digest((p.HERE/"pressure.py").read_bytes()),
             rounds=opt.rounds,cases={})
    require(KEY not in ENV,"inherited control")
    for k in opt.cases:
        job,=(j for j in family if j.source.stem==k)
        item=doc["cases"][k]=dict(input=digest(job.source.read_bytes()),runs=[],probe={},checks={})
        try:
            for i in range(opt.rounds):
                row=dict(order=order(i))
                for mode in row["order"]:
                    ENV[KEY]=mode
                    trial=measure(job,opt.engine,"base")
                    row[mode]=trial
                print(k,i,[row[v]["wall"]//10**6 for v in MODES],flush=True)
                item["runs"].append(row)
            for mode in MODES:
                ENV[KEY]=mode
                item["probe"][mode]=measure(job,opt.engine,"base",plugin)
            ENV.pop(KEY)
            base=job.direct(TOOL).success()
            item["product"]=base.signatures()
            for mode in MODES:
                require(all(r[mode]["product"]==item["product"] for r in [*item["runs"],item["probe"]]),"timing product")
                if mode!="off":
                    check=confirm(job,mode,opt.engine,base)
                    require(len(check["counts"])==item["probe"][mode]["collections"],"collection count")
                    item["checks"][mode]=check
            ratios(k,item)
        finally:
            ENV.pop(KEY,None)
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for name in ("archive","engine","out"):
        cli.add_argument(name,type=Path)
    cli.add_argument("--cases",nargs="+",choices=CASES,default=("action","utils"))
    cli.add_argument("--rounds",type=int,choices=(1,2,4,8),default=4)
    opt=cli.parse_args()
    opt.engine=opt.engine.resolve(strict=True)
    require(not opt.out.exists() and len(opt.cases)==len(set(opt.cases)),"bad selection or destination")
    with TemporaryDirectory() as t:
        result=main(Path(t).resolve(),opt)
    with opt.out.open("xb") as out:
        out.write(gzip.compress((json.dumps(result,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
