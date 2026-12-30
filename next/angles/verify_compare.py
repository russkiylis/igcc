#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify packaged comparisons using the extracted package identities and raw traces."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
from statistics import median

import verify_lab
import compare as test
import verify_angle as v
import verify_cases
from compare import digest, lab, need
from verify_angle import audit

HOSTS={
    "intel":("Intel(R) Core(TM) i3 CPU       M 380  @ 2.53GHz",["sse2","sse4_2"]),
    "amd":("AMD Ryzen 5 3600 6-Core Processor",["sse2","sse4_2","avx","avx2"]),
}


def folder(host):
    return lab.HERE/host/"results"


def evidence(host,key,sha=None):
    buf=gzip.decompress((folder(host)/(key+".json.gz")).read_bytes())
    need(not audit.PRIVATE.search(buf) and (sha is None or digest(buf)==sha),"report identity")
    return json.loads(buf)


def reference(screen):
    return prototype("screen" if screen else "first")


def prototype(key):
    raw=gzip.decompress((v.RESULTS/(key+".json.gz")).read_bytes())
    need(digest(raw)==json.loads((v.RESULTS/"identity.json").read_bytes())[key],"source study")
    base=json.loads(raw)
    v.validate(base,key)
    return base


def engines(first):
    raw=gzip.decompress((verify_lab.RESULTS/"installed.json.gz").read_bytes())
    package=json.loads((verify_lab.RESULTS/"package.json").read_bytes())
    need(digest(raw)==package["installed"],"package report")
    installed=json.loads(raw)
    verify_lab.installed_run(installed,first)
    return dict(lab5=dict(v.LAB["runtime"],cc1plus=v.LAB["cc1plus"]),lab6=installed["runtime"])


def session(s,row,d,total):
    trim=row["side"]=="trim"
    newer=row["side"]!="lab5"
    checked=d["mode"]=="check"
    common=dict(format=1,version=lab.VERSION if newer else v.LAB["version"],jobs=2,
                mode="edit",minimum=3,check=checked,interactive=True,overlap=True,
                keep=False,guards=False)
    if newer:
        common.update(angles=True,trim=trim,extra_parsers=0)
    need({k:x for k,x in s.items() if k not in ("close_ns","steps")}==common
         and 0<s["close_ns"]<=row["close_ns"] and len(s["steps"])==len(d["products"]),"launch settings")
    v.events(s,row,d,total,checked)
    goal=(18 if total==19 else 29) if newer else 0
    need([x["served"] for x in s["steps"]]==[goal]+[1]*len(v.src.KEYS),"changed shared coverage")
    for i,e in enumerate(s["steps"]):
        need(("trimmed" in e)==trim and 0<=e.get("trimmed",0)<d["jobs"] and
             (not trim or i or e["trimmed"]==1),"trim evidence")


def inputs(d,host,mode,ref,runtime,*,affinity=2):
    model,features=HOSTS[host]
    ids={("lab6" if k=="angle" else k):val for k,val in ref["compiler"].items()}
    versions={"lab5":"igcc-lab "+v.LAB["version"],"lab6":"igcc-lab "+lab.VERSION}
    need(d["format"]==1 and d["mode"]==mode and d["jobs"]==2 and d["versions"]==versions
         and d["host"]==dict(cpu=model,features=features,affinity=affinity),"wrong host or tool")
    need(d["script"]==digest(Path(test.__file__).read_bytes()) and d["inputs"]==ref["scripts"]
         and d["runtime"]==runtime and d["launcher"]==v.CLIENT and d["compiler"]==ids,
         "compiler identity")
    need(all(d[k]==ref[k] for k in ("options","changes","sources")),"inputs and flags")
    need([r["side"] for r in d["runs"]]==[k for order in test.ORDERS[mode] for k in order],
         "control order")
    total=v.products(d)
    need(d["products"][0]["objects"].keys()==ref["products"][0]["objects"].keys(),"file set")
    return total


def concurrency(d):
    for r in d["runs"]:
        intervals=r["steps"][0]["edges"]
        active=maximum=0
        for _,mark in sorted((t,m) for lo,hi in intervals.values() if lo<hi
                             for t,m in ((lo,1),(hi,-1))):
            active+=mark
            maximum=max(maximum,active)
        need(not active and maximum==2,"actual concurrency")
        if "report" in r:
            need(all(bool(t["idle"]["count"])==bool(e["served"])
                     for t,e in zip(r["steps"],r["report"]["steps"],strict=True)),
                 "parser lifetime")


def validate(d,host,mode,ref,runtime,*,affinity=2):
    total=inputs(d,host,mode,ref,runtime,affinity=affinity)
    v.steps(d,total,session,("lab5","lab6","trim"))
    concurrency(d)


def metrics(d):
    result={}
    for side in test.ORDERS[d["mode"]][0]:
        rows=[r for r in d["runs"] if r["side"]==side]
        times=list(zip(*(test.run.totals(r) for r in rows),strict=True))
        idle=[max(t["idle"]["pss_kib"] for t in r["steps"]) for r in rows]
        result[side]=[*(round(median(t)/1e9,3) for t in times),round(median(idle)/1024,1)]
    return result


def verify(host):
    root=folder(host)
    index=json.loads((root/"identity.json").read_bytes())
    expect=set(test.ORDERS)|({"cases"} if host=="intel" else set())
    need(set(index)==expect=={p.name[:-8] for p in root.glob("*.json.gz")},"complete study")
    first=reference(False)
    runtime=engines(first)
    if host=="intel":
        cases=evidence(host,"cases",index["cases"])
        need(cases["workers"]==2,"case workers")
        print(host,"cases",dict(verify_cases.check(cases,first)))
    for key in test.ORDERS:
        d=evidence(host,key,index[key])
        validate(d,host,key,reference(True) if key=="screen" else first,runtime)
        print(host,key,metrics(d))


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--host",choices=HOSTS,default="intel")
    arg=p.parse_args()
    verify(arg.host)
