#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the guarded compiler with a second build differing in lex.cc only."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import re
from statistics import median
from tempfile import TemporaryDirectory

import subset
from subset import HERE
import generate
import notice_cases as probes
import time_notices as timing
import verify_guarded as v
from common import digest,input_id,require,scripts

RESULTS=HERE/"results"
REPORTS={"screen":timing,"qt":timing,"cases":probes}
FILES=("build","generate.py","notice.inc","define.inc","subset.py","../guarded/cpp.mk","../guarded/guarded.mk")


def check_probes(d):
    schedule=[(list(flags),s) for flags in probes.LEVELS for s in (".h","_p.h")]
    require(d["subset"]==input_id(HERE/"subset.py") and len(d["cases"])==len(schedule),"case inputs")
    counts={0:0,1:0,125:0}
    with TemporaryDirectory() as name:
        for i,((flags,suffix),entry) in enumerate(zip(schedule,d["cases"],strict=True)):
            root=Path(name)/str(i)
            root.mkdir()
            require(entry["flags"]==flags and entry["suffix"]==suffix and
                    entry["sources"]==probes.create(root,suffix),"synthetic file hashes")
            for row,(case,_,_,status) in zip(entry["rows"],probes.CASES,strict=True):
                require(row["name"]==case,"test order")
                v.product(row["shared"],status,case in probes.NOTES)
                keys=("shared",) if status==125 else ("shared","ordinary","exp2")
                require(row==dict(name=case,**{k:row["shared"] for k in keys}),"direct control")
                counts[status]+=1
    print(sum(counts.values()),"comment requests",counts)


def check_qt(d,screen):
    base=timing.base
    flags=[*base.FLAGS,"-g",*base.DEFINES]
    require(d["helpers"]==timing.inputs() and d["screen"] is screen and
            d["mode"]=="full" and d["profile"]=="debug" and d["jobs"]==1 and
            d["plain"]==v.cpu(base.PLAIN) and d["source"]==subset.SOURCE and
            d["qt_inputs"]==input_id(Path(subset.qt.__file__)) and d["revision"]==subset.qt.REV and
            d["flags"]==flags and d["modules"]==list(base.MODULES) and d["moc"].endswith("6.8.2")
            and v.sha(d["predefs"]) and tuple(d["units"])==subset.UNITS and
            set(d["generated"])==set(subset.UNITS) and all(map(v.sha,d["generated"].values())),
            "Qt input or compiler mismatch")
    require(len(d["outputs"])==len(subset.UNITS),"output count")
    for item in d["outputs"]:
        v.product(item,0)
    orders=base.ORDER[:1] if screen else base.ORDER
    groups=(subset.PANE,subset.CONTAINER)
    for row,order in zip(d["times"],orders,strict=True):
        require(set(row)=={"order",*order} and all(len(row[k])==2 for k in order),"paired groups")
        for i,units in enumerate(groups):
            v.clocks(dict(order=row["order"],**{k:row[k][i] for k in order}),order,len(units),True)
    for name,indices in (("pane",[0]),("container",[1]),("total",[0,1])):
        series={key:median(sum(r[key][i]["wall"] for i in indices) for r in d["times"])/1e9
                for key in base.ORDER[0]}
        print("pilot" if screen else "full",name,*(f"{k} {w:.4f}" for k,w in series.items()),
              "same compiler",round(series["independent"]/series["shared"],3))


def verify(source=None,fast=None):
    meta=json.loads((RESULTS/"identity.json").read_bytes())
    control=json.loads((v.RESULTS/"identity.json").read_bytes())
    guarded=json.loads((HERE.parent/"qtguards/results/identity.json").read_bytes())["rebase"]
    require(meta["parent"]==guarded["compiler"] and meta["original"]==guarded["lexer"] and
            meta["compiler"]!=meta["parent"],"expected corrected file tracker")
    require(meta["format"]==1 and meta["reference"]==control["reference"] and
            meta["original"]==control["units"]["lex"]==generate.PIN and v.sha(meta["unit"]) and
            meta["compiler"] not in (meta["reference"],control["compiler"]) and
            meta["files"]=={k:input_id(HERE/k) for k in FILES} and bool(source)==bool(fast),"inputs")
    if source:
        raw=v.prepare.generate(source,fast)["lex"]
        require(meta["unit"]==digest(generate.generate(raw)),"generated lexer")
    require(set(meta["reports"])==set(REPORTS)=={p.name[:-8] for p in RESULTS.glob("*.json.gz")
            if p.name!="layout.json.gz"},"measurements")
    for key,module in REPORTS.items():
        raw=gzip.decompress((RESULTS/(key+".json.gz")).read_bytes())
        require(digest(raw)==meta["reports"][key] and
                not re.search(rb"/(home|tmp|work|Users)/|ssh-ed25519|192\.168\.",raw),"report digest")
        d=json.loads(raw)
        require(d["format"]==1 and d["compiler"]==v.cpu(meta["compiler"]) and
                d["reference"]==v.cpu(meta["reference"]) and d["inputs"]==scripts(module.__file__),
                "test harness")
        if key=="cases":
            check_probes(d)
        else:
            check_qt(d,key=="screen")


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--source",type=Path)
    cli.add_argument("--fast",type=Path)
    args=cli.parse_args()
    verify(args.source,args.fast)
