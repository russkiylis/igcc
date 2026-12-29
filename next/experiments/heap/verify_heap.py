#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify untimed collection probes separately from the compiler timing and memory samples."""
import json

import family as f
from pressure import HERE, POLICIES, ArgumentParser, Path, digest, gzip, order, prefixes, require, show
from verify_cost import ABSOLUTE, BASE, SHA, number, product

RESULTS=HERE/"results"
ENGINE=dict(target="x86_64-linux-gnu",cc1plus="83d711005d9ad40c1d11f079ef10e2a4b00c15e20fc22ed8b4a7e1d15af98963")
INITIAL={"settings":30706}
LIGHT={"main":963,"addkitoperation":690,"lexer":2,"messagemanager":297}
FAMILY={"action":3754,"core":2626,"qt":5748,"fetch":3439,"qtcprocess":3763,"utils":12162}


def read(name,pins):
    raw=gzip.decompress((RESULTS/(name+".json.gz")).read_bytes())
    require(digest(raw)==pins[name] and not ABSOLUTE.search(raw),"report")
    doc=json.loads(raw)
    require(doc["compiler"]==ENGINE and doc["reference"]==BASE and doc["archive"]==prefixes.ARCHIVE_SHA and
            doc["format"]==1 and doc["defaults"]==dict(expand=100,heapsize=262144),"compiler or settings")
    return doc


def counts(record,control,probe,functions):
    require(all(number(record[n]) for n in ("rss","wall","cpu","minor")) and
            type(record["major"]) is int and record["major"]>=0 and control==record["product"] and
            product(control),"time, RSS or output")
    fields=("functions","span_ns","collections","gc_ns")
    if probe:
        require(record["functions"]==functions and 0<=record["gc_ns"]<record["span_ns"]<=record["wall"] and
                type(record["collections"]) is int and record["collections"]>=0 and
                bool(record["collections"])==bool(record["gc_ns"]),"collection probe")
    else:
        require(not any(k in record for k in fields),"instrumentation in timed run")


def single(doc,cases,labels,n):
    require(doc["script"]==digest((HERE/"pressure.py").read_bytes()) and SHA.fullmatch(doc["library"])
            and doc["observer"]==digest((HERE.parent/"pass_cost/events.cc").read_bytes())
            and doc["flags"]=={k:list(POLICIES[k]) for k in labels} and set(doc["cases"])==set(cases),"tools")
    for k,c in doc["cases"].items():
        require(SHA.fullmatch(c["input"]) and len(c["rounds"])==n and set(c["probe"])==set(labels),"input")
        for i,row in enumerate(c["rounds"]):
            require(row["order"]==order(labels,i) and set(row)==set(labels)|{"order"},"run order")
            for label in labels:
                counts(row[label],c["product"],False,cases[k])
        for label in labels:
            counts(c["probe"][label],c["product"],True,cases[k])
        show(k,c,labels)


def family(doc,workers,n):
    require(doc["script"]==digest((HERE/"family.py").read_bytes()) and doc["helper"]==digest((HERE/"pressure.py").read_bytes())
            and doc["names"]==list(FAMILY) and set(doc["products"])==set(FAMILY) and doc["workers"]==workers
            and len(doc["runs"])==n and set(doc["probe"])==set(f.TOOLS) and doc["moc"] is None,"family setup")
    source=doc["source"]
    require(set(source["files"])=={k+".cpp" for k in f.CASES} and source["cut"]==164
            and all(SHA.fullmatch(d) for d in [*source["files"].values(),source["options"],source["prefix"]]),"Lua group")
    for i,row in enumerate(doc["runs"]):
        require(row["order"]==order(f.TOOLS,i) and set(row)==set(f.TOOLS)|{"order"},"family order")
        for name in f.TOOLS:
            data=row[name]
            results=data["results"]
            require(set(results)==set(FAMILY) and sum(v["wall"] for v in results.values())<=data["elapsed"]*workers
                    and max(v["wall"] for v in results.values())<=data["elapsed"],"invalid makespan")
            for k,rec in results.items():
                counts(rec,doc["products"][k],False,FAMILY[k])
    for name,probe in doc["probe"].items():
        require(set(probe)==set(FAMILY),"probe list")
        for k,rec in probe.items():
            counts(rec,doc["products"][k],True,FAMILY[k])
    f.summarize(doc)


def verify(archive=None):
    pins=json.loads((RESULTS/"checksums.json").read_text())
    require(set(pins)=={"first","ordinary","serial","parallel"}=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"reports")
    first,small,a,b=[read(k,pins) for k in ("first","ordinary","serial","parallel")]
    single(first,INITIAL,tuple(POLICIES),2)
    single(small,LIGHT,f.TOOLS,4)
    family(a,1,2)
    family(b,2,4)
    require(a["source"]==b["source"],"different Lua inputs")
    if archive:
        require(digest(archive.read_bytes())==prefixes.ARCHIVE_SHA,"Qt Creator archive")
        from creator import group,unpack
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as name:
            root=Path(name).resolve()
            unpack(root,archive)
            jobs,info=group(root,"lua")
            require(info==a["source"],"source or options")
            refs={j.source.stem:digest(j.source.read_bytes()) for j in jobs}
            refs["lexer"]=digest(group(root,"lexer")[0][0].source.read_bytes())
            for key in ("main","addkitoperation"):
                refs[key]=digest((root/"ide/src/tools/sdktool"/(key+".cpp")).read_bytes())
            for doc in (first,small):
                require(all(refs[k]==c["input"] for k,c in doc["cases"].items()),"source")


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--creator",type=Path)
    verify(cli.parse_args().creator)
