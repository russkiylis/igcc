#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit both four-way IRA trials without building GCC or installing the preview."""
from argparse import ArgumentParser
import gzip
import json
import re
from statistics import median

from ira import HERE, PIN, generate
import cover
from time_ira import SPEC as COST, BASIC
from time_trim import SPEC as TRIM
from trials import digest, prefixes, require, show, tasks

RESULTS=HERE/"results"
TOOLS=("build","ira.mk","ira.py","exercise.cc","memo.inc","policy.inc","time_ira.py","time_trim.py")
TESTS={"ira":COST,"trim":TRIM}
TRACK=json.loads((HERE.parents[1]/"launch/results/identity.json").read_text())
EMPTY=digest(b"")


def sha(s):
    return isinstance(s,str) and re.fullmatch("[a-f0-9]{64}",s)


def positive(x):
    return type(x) is int and x>0


def compiler(v):
    require(sha(v),"invalid compiler")
    return dict(cc1plus=v,target="x86_64-linux-gnu")


def counts(c):
    require(set(c)==set(COST.names) and all(type(v) is int and v>=0 for v in c.values()),"counters")
    require(c["contexts"]>0 and c["scans"]>=c["empty"] and c["operands"]>=c["pseudos"]
            and c["restricted"]>=c["saved"] and c["copied"]>=c["unused"]
            and c["lists"]>=c["blank"] and (c["blank"] or not c["skipped_blocks"])
            and (c["snapshots"] or not c["copied"]) and (c["empty"] or not c["alternatives"]),
            "inconsistent IRA events")


def outputs(products,labels):
    ref=products["exp2"]
    require(set(ref)=={"deps","obj","status","stderr"} and type(ref["status"]) is int and not ref["status"]
            and ref["stderr"]==EMPTY and sha(ref["deps"]) and sha(ref["obj"])
            and products=={k:ref for k in (*labels,"count","exp2")},"object, dependency or diagnostic mismatch")


def clocks(rows,spec,rounds):
    require(len(rows)==rounds,"incomplete timing run")
    for i,r in enumerate(rows):
        expected=spec.order(i)
        require(r["order"]==expected and set(r)=={"order",*expected} and
                all(set(r[k])=={"wall","cpu"} and all(map(positive,r[k].values())) for k in expected),
                "unbalanced trial or bad clock")


def basic(d,spec,info,control):
    require(d["format"]==1 and d["jobs"]==1 and d["qt"]==tasks.PIN and d["archive"]==prefixes.ARCHIVE_SHA
            and d["compiler"]==compiler(info["cc1plus"]) and d["reference"]==compiler(TRACK["reference"])
            and d["unit"]==info["unit"] and d["inputs"]==spec.identities(),"wrong experiment")
    require(set(d["cases"])==set(BASIC) and d["rounds"]==8,"workload")
    counters={}
    for key in BASIC:
        item=d["cases"][key]
        require(all(item[k]==control["cases"][key][k] and sha(item[k]) for k in ("source","options")),
                "source or flags changed")
        counts(item["counters"])
        counters[key]=item["counters"]
        outputs(item["products"],spec.sides)
        rows=item["times"]
        clocks(rows,spec,d["rounds"])
        show(key,rows,spec.sides)
    for side in spec.sides[1:]:
        percent=median(r[side]["wall"]/r["normal"]["wall"]-1
                       for q in d["cases"].values() for r in q["times"])
        print(f"{side}: median of 32 paired changes {percent:+.3%}")
    return counters


def read(path,expected):
    data=gzip.decompress(path.read_bytes())
    require(digest(data)==expected and not re.search(rb"/(?:work|home|tmp|Users|Volumes)/|192\.168\.|ssh-ed25519",data),
            "record or private path")
    return json.loads(data)


def expected_exits():
    mask=(1<<32)-1
    def f(argc):
        x=argc
        for k in range(48,0,-1):
            for i,u in enumerate((7,19,51*argc)):
                x^=u+(x>>2)
                if x & (1 << (k & 31)):
                    y=k+i
                    x=(((x+y)^x)-2*y)&mask
                else:
                    x=(x*(k|1)+(x&65535))&mask
        return x%211
    return [f(n) for n in (1,2,3,8)]


def branches(doc,info):
    require(all(doc[k]==v for k,v in cover.fixture().items()) and set(doc["cases"])==set(cover.OPTIONS)
            and doc["compiler"]==compiler(info["cc1plus"]) and doc["reference"]==compiler(TRACK["reference"]),
            "wrong branch test")
    for name,case in doc["cases"].items():
        outputs(case["products"],cover.LABELS)
        counts(case["counts"])
        c=case["counts"]
        require(0<c["blank"]<=c["lists"] and c["skipped_blocks"]>=c["blank"] and c["unused"]>0 and
                0<c["empty"]<c["scans"] and 0<c["saved"]<c["restricted"],"branch coverage")
        require(case["exits"]=={k:expected_exits() for k in cover.LABELS},"different program exits")
        print(name,c["blank"],"empty sets out of",c["lists"],"skipped",c["skipped_blocks"],"blocks")
    require(any(c["counts"]["blank"]<c["counts"]["lists"] for c in doc["cases"].values()),
            "missing nonempty set")


def verify(source=None):
    info=json.loads((RESULTS/"identity.json").read_text())
    require(info["format"]==1 and info["source"]==PIN and info["profile"]==TRACK["profdata"]
            and sha(info["unit"]) and info["cc1plus"]!=TRACK["reference"]
            and set(info["reports"])==set(TESTS)|{"cover"}=={f.name[:-8] for f in RESULTS.glob("*.json.gz")}
            and info["files"]=={k:digest((HERE/k).read_bytes()) for k in TOOLS},"build inputs")
    if source:
        require(digest(generate((source/"gcc/ira-costs.cc").read_bytes()))==info["unit"],"transformation")
    baseline=HERE.parent/"seen/results"
    control=read(baseline/"basic.json.gz",json.loads((baseline/"identity.json").read_text())["reports"]["basic"])
    branches(read(RESULTS/"cover.json.gz",info["reports"]["cover"]),info)
    pairs=[]
    for k,spec in TESTS.items():
        doc=read(RESULTS/(k+".json.gz"),info["reports"][k])
        pairs.append(basic(doc,spec,info,control))
    # Hash collisions use an address as part of the index. ASLR may affect
    # the number of hits, but not the number of requests or the results.
    for key in BASIC:
        left,right=(p[key] for p in pairs)
        require(all(v==right[k] for k,v in left.items() if k!="saved"),"different pass counts")
        print(key,"skip",left["empty"],"of",left["scans"],"reuse",left["saved"],"of",left["restricted"],
              "trim",left["unused"],"of",left["copied"],"bytes, blocks",left["skipped_blocks"])


if __name__=="__main__":
    from pathlib import Path
    ap=ArgumentParser(description=__doc__)
    ap.add_argument("--source",type=Path)
    verify(ap.parse_args().source)
