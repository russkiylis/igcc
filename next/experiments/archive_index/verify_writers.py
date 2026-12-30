#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check every changed object, relink, emitted diagnostic status, command order and recipe."""
from argparse import ArgumentParser
from contextlib import ExitStack
import gzip
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"angles"))
import verify_compare as c
import time_writers as schedule
import verify_index as idx
from time_writers import qt, need, sha, digest, src
from verify_angle import audit


def changes(ref,archive):
    items=json.loads((HERE/"changes.json").read_bytes())
    keys,_=schedule.sequence("balanced")
    need(items[:4]==ref["changes"] and [n for n,h in items]==keys and
         len(set(h for n,h in items))==16 and all(c.v.sha(h) for n,h in items),"edit inputs")
    if archive:
        with TemporaryDirectory() as folder:
            work=Path(folder)/"inputs"
            need(src.extract(archive,work)==ref["sources"],"Qt Creator source tree")
            _,files=schedule.edits(work,"balanced")
            need([[name,digest(buf)] for name,buf in files]==items,"edit bytes")
    return items


def validate(d,mode,host,ref,runtime,edits):
    idx.toolset(d["meta"],d["binary"],ref)
    need(d["writer_code"]==sha(Path(schedule.__file__)) and d["recipe"]==sha(schedule.RECIPE),
         "writer recipe")
    items=json.load(gzip.open(idx.RESULTS/"full.json.gz"))
    need(d["members"]==items["names"],"archive members")
    plans=schedule.ORDERS[mode]
    need([(r["side"],r["writer"]) for r in d["runs"]]==[s for order in plans for s in order],
         "compiler and writer order")
    keys,results=schedule.sequence(mode)
    reference=dict(ref,changes=edits[:len(keys)])
    orders=[tuple(k for k,w in order) for order in plans]
    with ExitStack() as stack:
        stack.enter_context(patch.dict(schedule.bench.ORDERS,{mode:orders}))
        stack.enter_context(patch.object(src,"KEYS",keys))
        stack.enter_context(patch.object(src,"OBSERVED",results))
        # The Ryzen writer trial allowed scheduling on all logical CPUs.
        # The command and measured Ninja concurrency must still both be two.
        c.validate(d,host,mode,reference,runtime,affinity=12 if host=="amd" else 2)
    for name in ("lib","app"):
        need(len({p[name] for p in d["products"]})==len(keys)+1,"unchanged linked artifact")
    for n in set(keys):
        unique={p["objects"][n]["obj"] for p in d["products"]}
        need(len(unique)==1+keys.count(n),"old object reused")
    for r in d["runs"]:
        for i,step in enumerate(r["steps"]):
            graph=step["edges"]
            if i:
                need(graph[keys[i-1]][1]<=graph[qt.LIB][0],"library updated before compilation")
            if i>2 and r["side"]=="lab6":
                need(r["report"]["steps"][i]["reused"]==1,"expected retained parser")


def metrics(d):
    out={}
    for s,w in schedule.ORDERS[d["mode"]][0]:
        rows=[r for r in d["runs"] if (r["side"],r["writer"])==(s,w)]
        def pieces(r):
            clean,edits,total=qt.totals(r)
            steps=r["steps"][1:]
            libs=[e["edges"][qt.LIB] for e in steps]
            return (clean/1e9,edits/1e9,sum(y-x for x,y in libs)/1000,total/1e9,
                    sum(t["ns"] for t in steps[2:])/1e9)
        out[s+"/"+w]=[round(median(column),3) for column in zip(*(pieces(r) for r in rows),strict=True)]
    return out


def verify(host,archive=None):
    base=HERE/("intel" if host=="intel" else "linked")/"results"
    manifest=json.loads((base/"identity.json").read_bytes())
    modes=set(schedule.ORDERS)|{"index-full"}
    need(set(manifest)==modes=={p.name[:-8] for p in base.glob("*.json.gz")},"incomplete comparison")
    ref=c.reference(False)
    runtime=c.engines(ref)
    edits=changes(ref,archive)
    for mode,checksum in manifest.items():
        raw=gzip.decompress((base/(mode+".json.gz")).read_bytes())
        need(digest(raw)==checksum and not audit.PRIVATE.search(raw),"record identity")
        d=json.loads(raw)
        if mode=="index-full":
            idx.check(d,"full",ref)
            print(host,mode,idx.b.summary(d))
            continue
        validate(d,mode,host,ref,runtime,edits)
        print(host,mode,metrics(d))


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--host",choices=c.HOSTS,default="intel")
    p.add_argument("--archive",type=Path)
    args=p.parse_args()
    verify(args.host,args.archive)
