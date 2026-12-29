#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit the recorded thin archive runs independently of ar, Qt and igcc."""
import gzip
import json
from pathlib import Path
from statistics import median
import sys

from check_members import HERE, LIBRARY, SIDES, TOOLS, digest, require
from time_thin import ORDERS, edits, prefixes, scripts, totals
import verify_ar
from verify_ar import audit, compiler, pos, sha
DEBUG=HERE.parents[1]/"debug"
sys.path.insert(0,str(DEBUG))
from stage import VERSION
from state_checks import transport
import app_checks as app

RESULTS=HERE/"results"


def session(row,products):
    report=row["report"]
    require(report["format"]==1 and report["version"]==VERSION and report["mode"]=="edit"
            and report["jobs"]==2 and report["minimum"]==3 and report["interactive"]
            and report["overlap"] and not report["check"] and pos(report["close_ns"])
            and report["close_ns"]<=row["close_ns"] and len(report["steps"])==17,"session settings")
    for i,(step,rec,prod) in enumerate(zip(report["steps"],row["steps"],products)):
        app.old.events(step,False,prod,rec["ns"],i==0)
        require((step["groups"],step["candidates"])==(7,23) and step["served"]==(1 if i else 17)
                and step["launched"]==(1 if i else 25) and step["reused"]>0,"reuse path")
        for event in step["events"]:
            transport(event)
        require(sum(bool(e.get("overlap")) for e in step["events"])==int(i>0),"assembly path")


def validate(report,profile,mode):
    identity=json.loads((DEBUG/"results/identity.json").read_text())
    require(report["engine"]==compiler(identity["cc1plus"]) and report["client"]==identity["client"]
            and report["reference"]==compiler(identity["reference"]),"driver or launcher")
    example=app.read("sdktool-"+profile+"-balanced",DEBUG/"results")
    require(report["format"]==1 and report["jobs"]==2 and report["profile"]==profile and report["mode"]==mode
            and report["source"]==prefixes.ARCHIVE_SHA and report["options"]==example["options"]
            and sha(report["rules"]) and report["scripts"]==scripts(),"recipe or C++ flags")
    control=verify_ar.read()
    require(report["tools"]==control["tools"] and set(report["tools"])==set(TOOLS)
            and report["members"]==control["members"] and len(report["members"])==23,"tools or files")
    apps=report["products"]
    keys=audit.edit_plan(dict(report,project="sdktool"))
    require(len({p["archives"][LIBRARY] for p in apps})==17,"unchanged member bytes")
    for product in apps:
        actual=[k for k in product["objects"] if k.startswith("CMakeFiles/sdktoolLib.dir/")]
        require(sorted(actual)==sorted(report["members"]) and set(product["archives"])=={LIBRARY},
                "objects used for archive")
    require([row["side"] for row in report["runs"]]==[k for group in ORDERS[mode] for k in group],
            "incorrect run order")
    by_side={}
    for row in report["runs"]:
        side=row["side"]
        steps=row["steps"]
        require([r["products"] for r in steps]==keys,"different objects, deps, archive data or program")
        session(row,apps)
        snapshots=[]
        for i,r in enumerate(steps):
            require(pos(r["size"]) and sha(r["archive"]) and pos(r["ns"]),"container or time")
            snapshots.append((r["archive"],r["size"]))
            graph=r["ninja"]
            edges,ms=graph["edges"],graph["ms"]
            require(edges["link"]==edges["archive"]==1 and edges["compile"]==(1 if i else 25)
                    and all(map(pos,edges.values())) and all(map(pos,ms.values()))
                    and all(pos(ms[k]) for k in ("compile","archive","link"))
                    and sum(ms.values())*1000000<=r["ns"]+2000000,"graph or elapsed time")
        require(snapshots==by_side.setdefault(side,snapshots),"unstable archive bytes")
    for tool in TOOLS:
        require(len(set(by_side[tool]))==17 and
                all(t[1]<s[1] and t[0]!=s[0] for s,t in zip(by_side[tool],by_side[tool+"-thin"])),
                "archive file kinds")
    return by_side


def summary(doc):
    grouped={k:[r for r in doc["runs"] if r["side"]==k] for k in SIDES}
    for side,group in grouped.items():
        times=[median(v) for v in zip(*(totals(row) for row in group))]
        print(doc["profile"],doc["mode"],side,"clean, edits, archive, link",
              *(round(v,4) for v in times),"bytes",group[0]["steps"][0]["size"])
    for tool in TOOLS:
        comparisons=[totals(thin)[1]/totals(base)[1]-1
                     for thin,base in zip(grouped[tool+"-thin"],grouped[tool])]
        print(tool,"paired edits",*(f"{v:+.2%}" for v in comparisons))


def read(path,pin):
    raw=gzip.decompress(path.read_bytes())
    require(digest(raw)==pin and not audit.PRIVATE.search(raw),"changed report or path leak")
    return json.loads(raw)


def verify():
    info=json.loads((RESULTS/"identity.json").read_text())
    require(info["format"]==1 and info["scripts"]==scripts(),"changed recipe")
    require(set(info["reports"])=={p.name[:-8] for p in RESULTS.glob("*.json.gz")}
            and "debug-screen" in info["reports"],"missing experiment")
    for name,pin in sorted(info["reports"].items()):
        data=read(RESULTS/(name+".json.gz"),pin)
        by_side=validate(data,*name.split("-"))
        require(data["rules"]==info["rules"],"CMake setup")
        print("identical ordinary snapshots",
              sum(a==b for a,b in zip(by_side["gnu"],by_side["llvm"])),"of 17")
        summary(data)


if __name__=="__main__":
    verify()
