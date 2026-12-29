#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit an earlier header boundary against an ideal later declaration boundary."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import re

from timing_depth import (HERE, LINES, MODES, PINS, TOOLS, data, digest, describe, order, prefixes,
                          require, tasks, unit)

OUT=HERE/"results"
INDEX=json.loads((HERE.parents[1]/"editor/results/identity.json").read_bytes())
CASES=json.loads((HERE/"cases.json").read_bytes())
REFUSAL=digest(b"igcc-resume: input changed before boundary or unreadable\n")


def sha(value):
    return isinstance(value,str) and re.fullmatch("[a-f0-9]{64}",value)


def positive(value):
    return type(value) is int and value>0


def read(key):
    raw=gzip.decompress((OUT/(key+".json.gz")).read_bytes())
    require(not re.search(rb"/(?:home|Users|work|tmp|Volumes)/|ssh-ed25519|192\.168\.|Authorization:",raw),
            "private data in report")
    return json.loads(raw),digest(raw)


def verify_changes(sdk=None,qt=None):
    require(CASES.keys()==LINES.keys(),"missing cases")
    for key,pin in CASES.items():
        kind=unit(key).split("-")[0]
        require(pin["inputs"][0]==PINS[kind] and all(map(sha,pin["inputs"])) and
                len(pin["inputs"])==len(set(pin["inputs"]))==6 and
                0<pin["cuts"][0]<pin["cuts"][1]<pin["total_bytes"],"cut or revision")
        if sdk is not None:
            src=qt if kind=="tasks" else sdk/(kind+".cpp")
            raw=src.read_bytes()
            cut,revs=data(key,raw)
            require(pin==dict(cuts=[tasks.focus.boundary(raw),cut],inputs=[digest(s) for s in revs],
                              total_bytes=len(raw)),"different source inputs")


def machine(key):
    return dict(cc1plus=INDEX[key],target="x86_64-linux-gnu")


def control(item):
    require(item==dict(deps=item["deps"],obj=item["obj"],status=0,stderr=digest(b"")) and
            all(sha(item[k]) for k in ("deps","obj")),"control object or warnings")


def side(row,controls):
    steps=row["rows"]
    require([v["product"] for v in steps]==controls,"wrong output")
    for entry in steps:
        require(all(positive(entry[k]) for k in ("maxrss_kib","minor_faults","user_us",
                "frontend_ns","assemble_ns","ns")) and type(entry["system_us"]) is int
                and entry["system_us"]>=0 and entry["frontend_ns"]+entry["assemble_ns"]==entry["ns"],
                "inconsistent phase data")
    require(all(positive(row[k]) for k in ("live","closed","tokens","offset","rss","setup"))
            and row["setup"]+sum(r["ns"] for r in steps)<=row["live"]<=row["closed"],
            "setup or total time")
    return row["tokens"],row["offset"]


def check(doc,rounds,limit,signatures):
    require(doc["format"]==1 and doc["rounds"]==rounds and doc["steps"]==limit and
            doc["engine"]==machine("cc1plus") and doc["reference"]==machine("reference") and
            doc["scripts"]=={name:digest((HERE/name).read_bytes()) for name in TOOLS} and
            doc["source"]==prefixes.ARCHIVE_SHA and doc["cases"].keys()==LINES.keys(),"wrong workload")
    for key in LINES:
        item=doc["cases"][key]
        pin=CASES[key]
        controls=item["controls"]
        require(len(controls)==limit==len({r["obj"] for r in controls}) and
                item["inputs"]==pin["inputs"][:limit] and item["cuts"]==pin["cuts"] and
                item["total_bytes"]==pin["total_bytes"] and sha(item["flags"]),"revision identity")
        for obj in controls:
            control(obj)
        require(item["recovery"]==dict(refused=dict(obj=None,deps=None,status=125,stderr=REFUSAL),
                                       resumed=controls[-1]),"stale prefix or failed recovery")
        rows=item["rounds"]
        require(len(rows)==rounds,"incomplete rounds")
        for i,pair in enumerate(rows):
            require(pair["order"]==list(order(i)),"order")
            h,d=[side(pair[m],controls) for m in MODES]
            require(h[0]<d[0] and h[1]==d[1],"not a deeper checkpoint or changed assembly prefix")
            signature=(item["flags"],h,d)
            require(signatures.setdefault(key,signature)==signature,"changed flags or parser state")
    require(signatures["main"][0]!=signatures["main-debug"][0] and
            signatures["tasks"][:2]==signatures["promise"][:2],"mixed options")


def verify(sdk=None,qt=None):
    verify_changes(sdk,qt)
    table=json.loads((OUT/"identity.json").read_bytes())
    require(table["cases"]==digest((HERE/"cases.json").read_bytes()) and table["format"]==1 and
            set(table["reports"])=={"pilot","full"},"report list")
    signatures={}
    for name,args in (("pilot",(1,3)),("full",(4,6))):
        doc,actual=read(name)
        require(actual==table["reports"][name],"changed report")
        check(doc,*args,signatures)
        print(name,len(LINES)*args[0]*args[1]*2,"timed results,",len(LINES)*args[1],
              "reference compiles,",len(LINES),"refusals and recoveries")
    for key in LINES:
        describe(key,doc["cases"][key]["rounds"])


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--sdk",type=Path,help="pinned Qt Creator sdktool source directory")
    p.add_argument("--qt",type=Path,help="pinned tst_qtconcurrenttask.cpp file")
    opts=p.parse_args()
    if (opts.sdk is None)!=(opts.qt is None):
        p.error("provide both --sdk and --qt")
    verify(opts.sdk,opts.qt)
