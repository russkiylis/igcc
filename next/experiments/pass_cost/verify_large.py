#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Match the two Lua input profiles to the compiler, archive and verified outputs."""
from argparse import ArgumentParser
from pathlib import Path
import gzip
import json
import tarfile

import large as m
import verify_cost as v
from observe import HERE, SHA, digest, prefixes, require, validate
from sample import EARLY, LATE

PIN = "12745ff5e25326d2eb81529fefb9ced67f66c813655364307a6b4a746f0689e4"
COUNTS = {"messagemanager": (297, 1203245, 0), "settings": (30706, 1360037, 3)}


def sources(archive):
    p=HERE.parent/"search/results"
    reference=json.loads(gzip.decompress((p/"reasons.json.gz").read_bytes()))
    data={k:reference["cases"][k] for k in COUNTS}
    if archive:
        require(digest(archive.read_bytes())==prefixes.ARCHIVE_SHA,"archive")
        need={prefixes.TREE+"src/plugins/lua/bindings/"+k+".cpp":k for k in COUNTS}
        with tarfile.open(archive,"r|gz") as stream:
            for part in stream:
                if part.isfile() and part.name in need:
                    k=need.pop(part.name)
                    require(digest(stream.extractfile(part).read())==data[k]["input"],"C++ source")
        require(not need,"missing archive members")
    return data


def case(k,c,ref):
    functions,tokens,collections=COUNTS[k]
    require(c["input"]==ref["input"] and c["cut"]==ref["cut"] and v.product(c["product"])
            and v.number(c["total"]) and all(v.number(c["split"][t]) for t in ("compiler","assembler","bytes"))
            and c["split"]["product"]==c["product"],"input and split")
    report=c["report"]
    require(all(0<report[n]<=report["TOTAL"] for n in ("phase parsing","phase lang. deferred",
                        "phase opt and generate","template instantiation")),"GCC time report")
    require([r["child"] for r in c["events"]]==[0,1] and [r["child"] for r in c["series"]]==[0,1,1,0],
            "run order")
    for r in c["events"]+c["series"]:
        require(r["product"]==c["product"],"product")
        keys=("rss","setup_ns","compiler","assembler","tokens")
        if r["child"]:
            require(all(v.number(r[t]) for t in keys) and r["tokens"]==tokens,"child profile")
        else:
            require(all(t not in r for t in keys),"ordinary profile")
    order=set()
    for r in c["events"]:
        validate(r,r["child"])
        require(r["collections"]==collections and bool(r["gc_ns"])==bool(collections)
                and r["stages"]["function"]["count"]==functions,"function or collection count")
        order.add(tuple((p["name"],p["index"],p["count"],p["kind"]) for p in r["passes"]))
    require(len(order)==1,"different passes")
    for r in c["series"]:
        count=sum(sum(counters.values()) for counters in r["phase"].values())
        require(set(r["phase"])=={EARLY,LATE} and 1001<=r["interval"]<=1443 and
                all(0<len(symbol)<=240 and v.number(n) for phase in r["phase"].values() for symbol,n in phase.items())
                and r["total"]==count and 0<count<131072,"sample counts")
    print(k,functions,"functions",[(e["span_ns"]//10**6,e["gc_ns"]//10**6) for e in c["events"]],
          "ms (span, within GC callbacks)",c["split"]["assembler"]//10**6,"ms assembler")


def verify(archive=None):
    raw=gzip.decompress((HERE/"large/creator.json.gz").read_bytes())
    require(not v.ABSOLUTE.search(raw) and digest(raw)==PIN,"report")
    doc=json.loads(raw)
    engine=json.loads((HERE.parent/"search/results/identity.json").read_text())["resolved"]["compiler"]
    require(doc["format"]==1 and doc["reference"]==v.BASE and doc["source"]==prefixes.ARCHIVE_SHA
            and doc["engine"]==dict(cc1plus=engine,target=v.BASE["target"]) and doc["rounds"]==2
            and doc["scripts"]=={k:digest((HERE/k).read_bytes()) for k in m.SCRIPTS}
            and set(doc["plugins"])=={"events","sample"} and all(SHA.fullmatch(s) for s in doc["plugins"].values())
            and set(doc["cases"])==set(m.KEYS)==set(COUNTS),"tools and data")
    refs=sources(archive)
    for k,c in doc["cases"].items():
        case(k,c,refs[k])
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--creator",type=Path)
    verify(cli.parse_args().creator)
