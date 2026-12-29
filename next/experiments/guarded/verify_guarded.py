#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline evidence checks for the guarded-header prototype, isolated from lab4."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import re
from statistics import median
from tempfile import TemporaryDirectory

from common import HERE,digest,input_id,require,scripts
import sys
# common loads the parent compiler harness, which also has probe.py and screen.py.
sys.path.insert(0,str(HERE))
import prepare
import probe
import screen
import time_qt as timing
from time_qt import qt

RESULTS=HERE/"results"
TRIALS={"screen":screen,"probe":probe,"qt-debug-pilot":timing,"qt-debug-full":timing,"qt-lean-full":timing}
FILES=("prepare.py","guards.inc","guarded-cut.inc","conditional.inc","symbols.inc","build","cpp.mk","guarded.mk",
       "../dwarf/dwarf.mk","../../lab/nested","../../lab/cxx","qt_inputs.py")
EMPTY=digest(b"")


def sha(value):
    return type(value) is str and bool(re.fullmatch("[a-f0-9]{64}",value))


def cpu(sig):
    require(sha(sig),"cc1plus digest")
    return dict(target="x86_64-linux-gnu",cc1plus=sig)


def load(key,meta):
    raw=gzip.decompress((RESULTS/(key+".json.gz")).read_bytes())
    require(digest(raw)==meta["reports"][key] and not re.search(rb"/(home|tmp|work|Users)/|ssh-ed25519|192\.168\.",raw),
            "unverified or private measurement")
    d=json.loads(raw)
    require(d["format"]==1 and d["inputs"]==scripts(TRIALS[key].__file__)
            and d["reference"]==cpu(meta["reference"]) and d["compiler"]==cpu(meta["compiler"]),"runner")
    return d


def product(s,status,warning=False):
    require(set(s)=={"status","obj","deps","stderr"} and type(s["status"]) is int and s["status"]==status
            and sha(s["stderr"]) and (s["stderr"]!=EMPTY)==(warning or status!=0),"status or diagnostics")
    if status==0:
        require(sha(s["obj"]) and sha(s["deps"]),"expected object and dependencies")
    elif status==125:
        require(s["obj"] is s["deps"] is None,"refusal wrote outputs")
    else:
        require(s["obj"] is None and (s["deps"] is None or sha(s["deps"])),"error outputs")


def probes(d):
    cases=d["cases"]
    expected=[(list(a),s) for a in probe.LEVELS for s in (".h","_p.h")]
    require([(c["flags"],c["suffix"]) for c in cases]==expected and set(d["refusals"])==set(probe.DANGERS),
            "switch corpus")
    counts={0:0,1:0,125:0}
    def check(rows,steps):
        for row,(name,status) in zip(rows,steps,strict=True):
            require(row["name"]==name,"source order")
            product(row["shared"],status,name=="warn")
            keys=("shared",) if status==125 else ("shared","direct","exp2")
            require(row==dict(name=name,**{k:row["shared"] for k in keys}),"reference disagreement")
            counts[status]+=1
    for case in cases:
        check(case["results"],probe.STEPS)
    for key,rows in d["refusals"].items():
        check(rows,(("long_component",125),("a",125 if key=="base_file" else 0)))
    print(sum(counts.values()),"guard requests",counts)


def positive(x):
    return type(x) is int and x>0


def clocks(row,order,num,qt):
    require(row["order"]==list(order) and set(row)=={"order",*order},"rotation")
    for side in order:
        a=row[side]
        shared=side=="shared"
        require(positive(a["wall"]) and type(a["setup"]) is int and
                (positive(a["setup"]) if shared else a["setup"]==0)
                and len(a["units"])==num and all(map(positive,a["units"]))
                and sum(a["units"])+a["setup"]<=a["wall"],"invalid clocks")
        if qt:
            for k in ("rss_kib","tokens"):
                require(positive(a[k]) if shared else a[k]==0,"parser state")


def check_screen(d):
    with TemporaryDirectory() as folder:
        root=Path(folder).resolve()
        jobs=screen.prepare(root)
        require(len(jobs)==3 and {p.name:input_id(p) for p in root.iterdir()}==d["sources"],"sample inputs")
    require(tuple(d["flags"])==screen.FLAGS and d["rounds"]==len(d["times"])==3 and d["jobs"]==1,"screen")
    for i,r in enumerate(d["times"]):
        clocks(r,[screen.SIDES[(i+j)%3] for j in range(3)],3,False)
    warnings=d["warnings"]
    require(warnings["flags"]==["-I" if f=="-isystem" else f for f in screen.FLAGS]
            and warnings["control"]==warnings["ordinary"],"prefix warning fallback")
    product(warnings["refused"],125)
    product(warnings["control"],0,True)
    p=d["outputs"]["exp2"]
    require(len(p)==3 and d["outputs"]=={k:p for k in screen.SIDES},"screen comparison")
    for v in p:
        product(v,0)
    print("screen",*(f"{s} {median(r[s]['wall'] for r in d['times'])/1e9:.4f}" for s in screen.SIDES))


def check_qt(d,profile,mode):
    units=qt.UNITS[:3] if mode=="pilot" else qt.UNITS
    flags=[*timing.FLAGS,"-g" if profile=="debug" else "-g0",*timing.DEFINES]
    require(d["profile"]==profile and d["mode"]==mode and d["jobs"]==1 and d["flags"]==flags
            and d["modules"]==list(timing.MODULES) and d["plain"]==cpu(timing.PLAIN)
            and d["source"]==qt.SOURCE and d["revision"]==qt.REV and d["qt_inputs"]==input_id(Path(qt.__file__))
            and tuple(d["units"])==units and sha(d["predefs"]) and d["moc"].endswith("6.8.2")
            and set(d["generated"])==set(units) and all(map(sha,d["generated"].values())),"Qt inputs")
    require(len(d["outputs"])==len(units),"Qt object count")
    for item in d["outputs"]:
        product(item,0)
    orders=timing.ORDER[:1] if mode=="pilot" else timing.ORDER
    for r,order in zip(d["times"],orders,strict=True):
        clocks(r,order,len(units),True)
    series={s:median(r[s]["wall"] for r in d["times"])/1e9 for s in timing.ORDER[0]}
    levels={k:median(r["shared"][k] for r in d["times"]) for k in ("rss_kib","tokens","setup")}
    print(profile,mode,*(f"{s} {v:.4f}" for s,v in series.items()),
          round(series["independent"]/series["shared"],3),"same binary",levels)


def verify(source=None,fast=None):
    meta=json.loads((RESULTS/"identity.json").read_text())
    exp=json.loads((HERE.parent/"plain/results/identity.json").read_text())
    require(meta["format"]==1 and meta["reference"]==exp["compiler"]["exp2"]
            and meta["compiler"]!=meta["reference"] and meta["originals"]==prepare.PINS and
            meta["files"]=={k:input_id(HERE/k) for k in FILES} and set(meta["units"])==set(prepare.PINS)
            and all(map(sha,meta["units"].values())) and bool(source)==bool(fast),"compiler inputs")
    if source:
        require(meta["units"]=={k:digest(v) for k,v in prepare.generate(source,fast).items()},"trial generation")
    require(set(meta["reports"])==set(TRIALS)=={p.name[:-8] for p in RESULTS.glob("*.json.gz")
            if p.name!="survey.json.gz"},"reports")
    check_screen(load("screen",meta))
    probes(load("probe",meta))
    for key in TRIALS:
        if key.startswith("qt-"):
            check_qt(load(key,meta),*key.split("-")[1:])


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path)
    p.add_argument("--fast",type=Path)
    args=p.parse_args()
    verify(args.source,args.fast)
