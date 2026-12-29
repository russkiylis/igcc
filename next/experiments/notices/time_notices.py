#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the same eight sources with two different common private Qt headers."""
from argparse import ArgumentParser, Namespace
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import subset
from subset import HERE, PANE, CONTAINER, selection
import time_qt as base
from common import initial, save, compiler, input_id, require


def inputs():
    return {p.name:input_id(p) for p in (Path(subset.__file__),Path(base.__file__),
                                       Path(subset.qt.__file__))}


def trial(root,args):
    tool=args.tool.resolve()
    doc=initial(tool,__file__)
    gnu=base.baseline(root,args.plain)
    doc.update(plain=compiler(gnu),times=[],helpers=inputs(),screen=args.screen)
    drivers=dict(plain=gnu,exp2=base.REFERENCE,independent=tool)
    with selection():
        jobs=base.setup(root,Namespace(mode="full",profile="debug",source=args.source,
                                      private=args.private),doc)
    groups=(jobs[:len(PANE)],jobs[len(PANE):])
    require([tuple(t.source.stem for t in group) for group in groups]==[PANE,CONTAINER],"order")
    runs=base.ORDER[:1] if args.screen else base.ORDER
    for turn in runs:
        results={}
        item={"order":turn}
        for k in turn:
            item[k]=[]
            objects=[]
            for group in groups:
                clocks,products=base.once(group,drivers,k)
                item[k].append(clocks)
                objects.extend(products)
            results[k]=objects
            print(k,*(f"{q['wall']/1e9:.4f}" for q in item[k]),flush=True)
        verified=[]
        for i,x in enumerate(results["plain"]):
            require(not x.diagnostics,"unexpected diagnostics")
            for k in turn:
                try:
                    x.check(results[k][i])
                except ValueError:
                    print("mismatch",k,jobs[i].source.name,flush=True)
                    raise
            verified.append(x.signatures())
        require(doc.setdefault("outputs",verified)==verified,"inconsistent objects")
        doc["times"].append(item)
    print("seconds",*(f"{k} {median(sum(c['wall'] for c in t[k]) for t in doc['times'])/1e9:.3f}"
                      for k in runs[0]))
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("tool",type=Path)
    p.add_argument("report",type=Path)
    for key in ("source","private","plain"):
        p.add_argument("--"+key,type=Path,required=True)
    p.add_argument("--screen",action="store_true")
    opt=p.parse_args()
    require(not opt.report.exists(),"existing output")
    with TemporaryDirectory() as folder:
        result=trial(Path(folder).resolve(),opt)
    save(result,opt.report)
