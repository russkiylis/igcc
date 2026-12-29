#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Upper bound from known late boundaries. No live build consumes these outputs."""
from argparse import ArgumentParser
from dataclasses import replace
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from trials import TOOL, compiler, digest, jobs, prefixes, require, tasks, save
from timing_focus import variants
from focus import SingleFile

PINS={
    "main":"58a34768c6a6e44bc07f9c608480ff9329a508560eab4382a9672dc023044a90",
    "addkitoperation":"bf9a02c767a9db1aef2728eafb6492d84df068fddbd7c1bd653e2227cccd1b3b",
    "getoperation":"214fefa80c4a84d961ba573f38b20767df182d7f4b11dfa45a15938ec62d8052",
    "tasks":tasks.PIN,
}
# A complete earlier definition is followed by a top-level declaration.
LINES={"main":52,"main-debug":52,"addkitoperation":723,"getoperation":128,"tasks":41,"promise":185}
MODES=("headers","definition")
TOOLS=("timing_depth.py","../trials.py","../pass_cost/observe.py","../focus/qt_tasks.py",
       "../focus/timing_focus.py","../focus/focus.py","../resume/driver.py")


def unit(key):
    return "tasks" if key=="promise" else key


def data(key,original):
    require(digest(original)==PINS[unit(key).split("-")[0]],"wrong source")
    cut=sum(map(len,original.splitlines(keepends=True)[:LINES[key]]))
    left,right=original[:cut],original[cut:]
    require(left.rstrip().endswith((b"}",b"#endif")) and right,"boundary")
    if key in ("main","main-debug"):
        entries=variants(original)[:5]
    elif key=="tasks":
        entries=[b for k,b in list(tasks.revisions(original))[:5]]
    elif key=="promise":
        entries=[]
        expr=b"(&incrementWithPromise).withArguments(1).spawn().result(), 2"
        require(right.count(expr)==1,"promise expression")
        for n in (8,9,7,3,4):
            expr2=f"(&incrementWithPromise).withArguments({n}).spawn().result(), {n+1}".encode()
            entries.append(left+right.replace(expr,expr2))
    elif key=="addkitoperation":
        entries=[left+right.replace(b"map.insert(VERSION, 1)",f"map.insert(VERSION, {i})".encode())
                 for i in (2,4,6,5,3)]
    else:
        entries=[left+right.replace(b"QLatin1Char('/')",f"QLatin1Char('{c}')".encode()) for c in "|:.#-"]
    require(len({original,*entries})==6 and all(b.startswith(left) for b in entries),"invalid edits")
    return cut,[original,*entries]


def signature(job,root):
    return digest(b"\0".join(s.replace(str(root),"<ROOT>").encode() for s in [*job.flags,job.target]))


def capture(job,engine,sources,limit):
    seq=[]
    job.write(sources[0])
    start=monotonic_ns()
    with SingleFile(job,engine) as parent:
        record=dict(setup=parent.setup_ns,rss=parent.rss_kib,tokens=parent.tokens,offset=parent.asm_offset,rows=[])
        for body in sources[:limit]:
            if seq:
                job.write(body)
            step=parent.compile().success()
            require(not step.diagnostics and b".gch" not in step.deps,"warning or PCH")
            seq.append(step)
        ended=monotonic_ns()
    record.update(live=ended-start,closed=monotonic_ns()-start)
    # Hashing and comparisons are outside all compiler timers.
    for r in seq:
        record["rows"].append(dict(ns=r.elapsed,product=r.signatures(),**r.detail))
    return record


def recovery(job,engine,sources):
    job.write(sources[0])
    with SingleFile(job,engine) as parent:
        job.write(b"\n"+sources[-1])
        reject=parent.compile()
        require(reject.status==125 and not reject.obj and not reject.deps
                and b"input changed before boundary" in reject.diagnostics,"wrong prefix not rejected")
        job.write(sources[-1])
        resume=parent.compile().success()
    return dict(refused=reject.signatures(),resumed=resume.signatures())


def order(i):
    return MODES[::-1] if i%4 in (1,2) else MODES


def summary(pair):
    edits=[]
    totals=[]
    for mode in MODES:
        row=pair[mode]
        edits.append(sum(r["ns"] for r in row["rows"][1:]))
        totals.append(row["closed"])
    return edits,totals


def describe(key,items):
    for n,part in enumerate(("edits","complete")):
        pairs=[summary(row)[n] for row in items]
        before,after=[median(col)/1e9 for col in zip(*pairs)]
        ratio=median(b/a for a,b in pairs)
        print(f"{key} {part} {before:.4f} -> {after:.4f} s ({ratio-1:+.2%})",flush=True)


def screen(job,origin,engine,root,key,rounds,limit):
    cut,sources=data(key,origin)
    deep=replace(job,cut=cut)
    require(deep.cut>job.cut,"no completed declarations")
    items=[]
    case=dict(cuts=[job.cut,cut],inputs=[digest(t) for t in sources[:limit]],flags=signature(job,root),
              total_bytes=len(origin),rounds=items,controls=[])
    for i in range(rounds):
        pair=dict(order=order(i))
        for mode in pair["order"]:
            active=job if mode=="headers" else deep
            pair[mode]=capture(active,engine,sources,limit)
        items.append(pair)
        describe(key,items)
    # Controls after the timed runs. Never use trial objects as build products.
    case["recovery"]=recovery(deep,engine,sources[:limit])
    for i,src in enumerate(sources[:limit]):
        job.write(src)
        r=job.direct(TOOL).success()
        want=r.signatures()
        case["controls"].append(want)
        require(not r.diagnostics and b".gch" not in r.deps and
                all(t[m]["rows"][i]["product"]==want for t in items for m in MODES),
                ("output mismatch",key,i))
    require(case["recovery"]["resumed"]==case["controls"][-1],"failed recovery")
    require(len({q["obj"] for q in case["controls"]})==limit,"edit had no effect")
    job.write(origin)
    print(key,limit,"controls match, stale prefix refused and parent recovered",flush=True)
    return case


def run(root,o):
    requested=list(dict.fromkeys(unit(k) for k in o.cases))
    plan=dict(jobs(root,o.archive,o.qt,requested))
    require(set(plan)==set(requested),"missing input")
    doc=dict(format=1,engine=compiler(o.engine),reference=compiler(TOOL),
             source=prefixes.ARCHIVE_SHA,rounds=o.rounds,steps=o.steps,
             scripts={p:digest((HERE/p).read_bytes()) for p in TOOLS},cases={})
    for key in o.cases:
        job=plan[unit(key)]
        doc["cases"][key]=screen(job,job.source.read_bytes(),o.engine,root,key,o.rounds,o.steps)
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for arg in ("engine","archive","qt","report"):
        cli.add_argument(arg,type=Path)
    cli.add_argument("--rounds",type=int,choices=(1,4,8),default=1)
    cli.add_argument("--steps",type=int,choices=(2,3,6),default=3)
    cli.add_argument("--cases",nargs="+",choices=LINES,default=list(LINES))
    opt=cli.parse_args()
    require(not opt.report.exists() and len(set(opt.cases))==len(opt.cases),"invalid output or workload")
    opt.engine=opt.engine.resolve(strict=True)
    with TemporaryDirectory() as tmp:
        doc=run(Path(tmp).resolve(),opt)
    save(opt.report,doc)
