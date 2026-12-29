#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Rebuild the outcome matrix without treating a crash as an expected C++ rejection."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import gzip
import json
import re

from cases import HERE, CASES, DIALECTS
from probe import digest, expected, file_sha, stamp
from generate import generate, PIN

RESULTS=HERE/"results"
TOOLS={"arm":{"homebrew","apple"},"linux":{"gnu","native","exp2","lab5","debian","clang"},
       "trial":{"trial"}}
FIXTURES={k:digest(v.encode()) for k,(_,v) in CASES.items()}

def need(cond,issue):
    if not cond:
        raise ValueError(issue)

def validate(data,kind):
    need(data["kind"]==kind and data["format"]==1 and data["scripts"]==stamp() and
         data["sources"]==FIXTURES and data["tools"].keys()==TOOLS[kind],"provenance")
    table={}
    for name,detail in data["tools"].items():
        meta=detail["compiler"]
        need(meta["target"].startswith(("arm64-apple-","aarch64-apple-") if kind=="arm" else "x86_64-")
             and re.fullmatch(r"[a-f0-9]{64}",meta["image"]) and meta["version"],"target")
        need(detail["cases"].keys()==set(DIALECTS),"missing dialects")
        totals=Counter()
        differences=[]
        for dialect,rows in detail["cases"].items():
            need(rows.keys()==CASES.keys(),"missing probes")
            for key,p in rows.items():
                what=p["result"]
                need(what in {"accept","no_match","static_assert","ice_hash","other_diagnostic"}
                     and type(p["rc"]) is int and (p["rc"]==0)==(what=="accept")
                     and (what=="ice_hash" or p["rc"] in (0,1)) and
                     re.fullmatch(r"[a-f0-9]{64}",p["stderr"]) and
                     (what=="accept" or p["stderr"]!=digest(b"")),"invalid result")
                ok=what==expected(key)
                totals["correct" if ok else "ice" if what=="ice_hash" else "other"]+=1
                if not ok:
                    differences.append([dialect,key,what])
        table[name]=dict(counts=dict(totals),differences=differences)
    return table


def check(source=None):
    ids=json.loads((RESULTS/"identity.json").read_bytes())
    need(ids["unit"]==PIN and ids["scripts"]=={f:file_sha(HERE/f) for f in ("build","generate.py")},
         "compiler recipe")
    if source:
        need(digest(generate(source))==ids["replacement"],"translation unit")
    old=json.loads((HERE.parent/"plain/results/identity.json").read_bytes())
    header=json.load(gzip.open(HERE.parent.parent/"headers/results/templates-balanced.json.gz"))["compiler"]
    package=json.loads((HERE.parent.parent/"headers/results/package.json").read_bytes())
    want=dict(gnu=header["plain"]["cc1plus"],native=old["inputs"]["original/cc1plus"],
              exp2=old["compiler"]["exp2"],lab5=package["cc1plus"],trial=ids["compiler"])
    table={}
    need(set(ids["reports"])==set(TOOLS),"report set")
    for kind,sha in ids["reports"].items():
        raw=gzip.decompress((RESULTS/(kind+".json.gz")).read_bytes())
        need(digest(raw)==sha and not re.search(rb"/(Users|home|Volumes|work|tmp)/",raw),"report file")
        doc=json.loads(raw)
        table.update(validate(doc,kind))
        for k,d in doc["tools"].items():
            if k in want:
                need(d["compiler"]["image"]==want[k],"wrong image "+k)
    need(table==json.loads((RESULTS/"outcomes.json").read_bytes()),"matrix")
    for tool,x in table.items():
        print(tool,x["counts"])
    return table

if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--source",type=Path)
    check(cli.parse_args().source)
