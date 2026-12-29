#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Short timing screen for #ifndef and three differently named private headers."""
from argparse import ArgumentParser
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import monotonic_ns

from common import Parser,REFERENCE,digest,initial,input_id,job,require,save

SOURCES=("one","secondary","longer_widget_component")
FLAGS=("-std=c++20","-O0","-g","-fPIC","-isystem","/usr/include/x86_64-linux-gnu/qt6",
       "-isystem","/usr/include/x86_64-linux-gnu/qt6/QtCore")
SIDES=("exp2","independent","shared")


def prepare(root):
    jobs=[]
    for i,key in enumerate(SOURCES):
        source=root/(key+".cpp")
        header=root/(key+"_p.h")
        guard=key.upper()+"_P_H"
        header.write_text(f"""// internal
#ifndef {guard}
#define {guard}

#include <QtCore/qstring.h>

struct Entry_{key} {{ QString text; int value; }};
#endif
""")
        source.write_text(f"""// example
#include "{header.name}"
#include "{header.name}"
QString format_{key}(const Entry_{key}& item) {{
    return item.text + QString::number(item.value + {i});
}}
""")
        jobs.append(job(root,source,FLAGS))
    return jobs


def once(jobs,tool,side):
    start=monotonic_ns()
    setup=0
    if side=="shared":
        with Parser(jobs[0],tool) as parent:
            require(not parent.prefix_diagnostics,"prefix diagnostic")
            setup=parent.setup_ns
            products=[parent.sibling(t.source) for t in jobs]
    else:
        driver=tool if side=="independent" else REFERENCE
        products=[t.direct(driver) for t in jobs]
    wall=monotonic_ns()-start
    for p in products:
        p.success()
        require(not p.diagnostics,"unexpected warning")
    return dict(wall=wall,setup=setup,units=[p.elapsed for p in products]),products


def diagnostic_case(root,tool):
    # Without CMake's system classification, GCC 16.2 warns in a Qt header.
    # A sibling must never inherit a diagnostic naming the previous source.
    flags=["-I" if f=="-isystem" else f for f in FLAGS]
    a,b=[job(root,root/(k+".cpp"),flags) for k in SOURCES[:2]]
    reference=b.direct(REFERENCE).success()
    require(b"-Wsfinae-incomplete" in reference.diagnostics and
            b.source.name.encode() in reference.diagnostics,"expected ordinary Qt warning")
    with Parser(a,tool) as parent:
        require(b"-Wsfinae-incomplete" in parent.prefix_diagnostics,"expected prefix warning")
        refusal=parent.sibling(b.source)
        require(refusal.status==125 and refusal.obj is refusal.deps is None,"unsafe diagnostic reuse")
    ordinary=b.direct(tool).success()
    reference.check(ordinary)
    return dict(flags=flags,control=reference.signatures(),refused=refusal.signatures(),
                ordinary=ordinary.signatures())


def trial(root,tool,rounds):
    jobs=prepare(root)
    doc=initial(tool,__file__)
    doc.update(jobs=1,sources={p.name:input_id(p) for p in root.iterdir()},flags=FLAGS,rounds=rounds,times=[])
    for i in range(-1,rounds):
        order=[SIDES[(j+i)%3] for j in range(3)]
        row={"order":order}
        for k in order:
            row[k],_=once(jobs,tool,k)
        if i>=0:
            doc["times"].append(row)
        print(i,*(f"{k} {row[k]['wall']/1e9:.4f}" for k in SIDES),flush=True)
    doc["outputs"]={}
    for side in SIDES:
        _,results=once(jobs,tool,side)
        if side=="exp2":
            baseline=results
        for p,ref in zip(results,baseline,strict=True):
            p.check(ref)
        doc["outputs"][side]=[p.signatures() for p in results]
    values={k:median(r[k]["wall"] for r in doc["times"]) for k in SIDES}
    print("median ratio to exp2",round(values["exp2"]/values["shared"],3),
          "same compiler",round(values["independent"]/values["shared"],3))
    doc["warnings"]=diagnostic_case(root,tool)
    return doc


if __name__=="__main__":
    args=ArgumentParser(description=__doc__)
    args.add_argument("tool",type=Path)
    args.add_argument("output",type=Path)
    args.add_argument("--rounds",type=int,choices=(3,6,9),default=3)
    opt=args.parse_args()
    require(not opt.output.exists(),"existing report")
    with TemporaryDirectory() as d:
        data=trial(Path(d).resolve(),opt.tool.resolve(),opt.rounds)
    save(data,opt.output)
