#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure the DWARF variant with different lengths of qmlcachegen path comments."""
from argparse import ArgumentParser
from dataclasses import replace
import gzip
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"dwarf"))
from probe import OPTIONS, SingleFile, compare, need, digest, compiler, REF
sys.path.insert(0,str(HERE.parent/"qml"))
import prepare as q

FILES=("probe_qml.py","../dwarf/probe.py","../focus/debug_modes.py","../focus/focus.py",
       "../qml/prepare.py","../qml/inputs.py","../qml/inputs.json",
       "../resume/driver.py","../watch/branch.py")


def measure(jobs,engine,mode):
    batch=[]
    for job in jobs:
        i=job.flags.index("-g0")
        batch.append(replace(job,flags=[*job.flags[:i],*OPTIONS[mode],*job.flags[i+1:]]))
    start=monotonic_ns()
    with SingleFile(batch[0],engine) as parent:
        setup=parent.setup_ns
        attempts=[parent.sibling(job.source) for job in batch]
    done=monotonic_ns()
    controls=[job.direct(REF).success() for job in batch]
    end=monotonic_ns()
    print(mode,len(batch),"shared, fresh",round((done-start)/1e9,4),round((end-done)/1e9,4),flush=True)
    rows=[]
    for job,c,r in zip(batch,attempts,controls,strict=True):
        row=compare(c,r)
        row.update(file=job.source.name,ns=c.elapsed,reference_ns=r.elapsed)
        if c.signatures()!=r.signatures():
            print(job.source.name,c.status,[k for k,v in c.signatures().items() if r.signatures()[k]!=v],
                  row.get("changed",[])[:8],flush=True)
        rows.append(row)
    print(sum(r["candidate"]==r["reference"] for r in rows),"matched",flush=True)
    return dict(mode=mode,shared=done-start,fresh=end-done,setup=setup,rows=rows)


def run(root,o):
    info,jobs=q.generate(root,o.sources.resolve(strict=True),o.count,"-O0")
    tool=o.engine.resolve(strict=True)
    return dict(format=1,compiler=compiler(tool),reference=compiler(REF),inputs=info,
                scripts={k:digest((HERE/k).read_bytes()) for k in FILES},
                runs=[measure(jobs,tool,f) for f in o.modes])


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for k in ("engine","sources","out"):
        cli.add_argument(k,type=Path)
    cli.add_argument("--count",type=int,default=6)
    cli.add_argument("--modes",nargs="+",choices=OPTIONS,default=["normal"])
    opts=cli.parse_args()
    need(not opts.out.exists() and len(set(opts.modes))==len(opts.modes),"duplicate output or modes")
    with TemporaryDirectory() as tmp:
        result=run(Path(tmp).resolve(),opts)
    with opts.out.open("xb") as out:
        out.write(gzip.compress((json.dumps(result,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
