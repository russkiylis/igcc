#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate compiler, input, pass and sample identities and rebuild the local phase summaries."""
from collections import Counter
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import re
import tarfile

import observe as o
import sample as s
from observe import HERE, SOURCES, SHA, digest, prefixes, require

RESULTS = HERE/"results"
BASIC = (*SOURCES, "lexer")
DEBUG = ("main-debug","tasks")
COUNTS = {"main":963,"main-debug":963,"findkeyoperation":294,"getoperation":389,"rmdeviceoperation":331,
          "addkitoperation":690,"lexer":2,"tasks":245}
ABSOLUTE = re.compile(rb"/(?:Users|home|work|tmp|Volumes)/|192\.168\.|ssh-ed25519")
EMPTY = digest(b"")
LAB = json.loads((HERE.parents[1]/"launch/results/identity.json").read_text())
LIVE = dict(cc1plus=LAB["cc1plus"],target="x86_64-linux-gnu")
BASE = dict(cc1plus=LAB["reference"],target="x86_64-linux-gnu")


def number(x):
    return type(x) is int and x>0


def read(k, ids):
    raw = gzip.decompress((RESULTS/(k+".json.gz")).read_bytes())
    require(not ABSOLUTE.search(raw) and digest(raw)==ids[k],"report contents")
    doc = json.loads(raw)
    require(doc["archive"]==prefixes.ARCHIVE_SHA and doc["format"]==1,"dataset")
    return doc


def source_hashes(archive, qt):
    old = json.loads(gzip.decompress((HERE.parent/"once/results/timing.json.gz").read_bytes()))
    result = {"tasks":o.tasks.PIN,"lexer":old["cases"]["lexer"]["source"]}
    if qt:
        require(digest(qt.read_bytes())==o.tasks.PIN,"QtConcurrent test")
    if archive:
        require(digest(archive.read_bytes())==prefixes.ARCHIVE_SHA,"Qt Creator source")
        members={prefixes.TREE+"src/tools/sdktool/"+k+".cpp":k for k in SOURCES}
        with tarfile.open(archive,"r|gz") as tar:
            for e in tar:
                if e.isfile() and e.name in members:
                    result[members.pop(e.name)]=digest(tar.extractfile(e).read())
        require(not members,"missing sdktool sources")
        result["main-debug"]=result["main"]
    return result


def product(item):
    return item["status"]==0 and item["stderr"]==EMPTY and all(SHA.fullmatch(item[k]) for k in ("deps","obj"))


def case(key, item, repeats):
    require(all(SHA.fullmatch(item[k]) for k in ("input","options")) and product(item["product"])
            and 0 < item["cut"] < 8193,"input or artifacts")
    expected = [".debug_str",".rela.debug_info"] if key in DEBUG else []
    require(item["producer_control"]==expected, "debug producer control")
    order = [n for i in range(repeats) for n in (i%2,1-i%2)]
    require([r["child"] for r in item["runs"]]==order,"missing invocation or wrong order")
    signatures = set()
    for row in item["runs"]:
        o.validate(row,row["child"])
        require(row["product"] == item["product"] and number(row["plain_ns"]) and
                0 < row["span_ns"] < row["trial_ns"], "mismatch or unrealistic interval")
        require(row["stages"]["function"]["count"]==COUNTS[key],"function count")
        for label in ("rss","tokens","setup_ns"):
            require((number(row[label]) if row["child"] else label not in row),"prefix metrics")
        signatures.add(tuple((p["index"],p["kind"],p["name"],p["count"]) for p in row["passes"]))
    require(len(signatures)==1,"changed pass sequence or frequency")


def events(doc,keys,repeats,expected):
    require(doc["version"]==LIVE and doc["control"]==BASE and doc["tasks"]==o.tasks.PIN
            and doc["plugin"]==digest((HERE/"events.cc").read_bytes()) and SHA.fullmatch(doc["library"])
            and doc["script"]==digest((HERE/"observe.py").read_bytes())
            and doc["repeats"]==repeats and set(doc["cases"])==set(keys),"observation plan")
    for k in keys:
        item = doc["cases"][k]
        if k in expected:
            require(item["input"]==expected[k],"source fingerprint")
        case(k,item,repeats)


def sampled(doc, observed, repeats):
    require(doc["engine"]==LIVE and doc["release"]==BASE and doc["repeat"]==repeats
            and doc["inputs"]=={k:digest((HERE/k).read_bytes()) for k in ("observe.py","sample.py","sample.cc")}
            and SHA.fullmatch(doc["plugin"]) and set(doc["cases"])==set(BASIC) and doc["symbols"]>10000,
            "sampling plan")
    for k, item in doc["cases"].items():
        ref=observed["cases"][k]
        require(item["source"]==ref["input"] and item["cut"]==ref["cut"] and product(item["product"]),
                "sampling input")
        require([r["child"] for r in item["series"]]==[n for i in range(repeats) for n in (i%2,1-i%2)],
                "sample order")
        for row in item["series"]:
            require(row["product"]==item["product"] and set(row["phase"])=={s.EARLY,s.LATE}
                    and 1001<=row["interval"]<=1443, "sample capture")
            total=0
            for freq in row["phase"].values():
                require(all(number(v) and 0<len(label)<=240 for label,v in freq.items()),"invalid symbol count")
                total+=sum(freq.values())
            require(total==row["total"] and 0<total<131072,"incomplete samples")


def phases(doc, names):
    for k in names:
        rows = doc["cases"][k]["runs"]
        for mode in (0,1):
            parts = [r for r in rows if r["child"]==mode]
            span = sum(r["span_ns"] for r in parts)
            bins = [100*sum(r["stages"][label]["ns"] for r in parts)/span for label in o.STAGES]
            print(k, "child" if mode else "ordinary", f"{span/len(parts)/1e6:.1f} ms",
                  *(f"{v:.1f}" for v in bins), COUNTS[k],sum(p["count"] for p in parts[0]["passes"]))


def histogram(doc, keys, child, phase):
    total=Counter()
    for k in keys:
        for r in doc["cases"][k]["series"]:
            if r["child"]==child:
                total.update(r["phase"][phase])
    return total


def verify(archive=None,qt=None):
    inputs = source_hashes(archive,qt)
    ids=json.loads((RESULTS/"digests.json").read_text())
    require(set(ids)=={"ordinary","debug","samples"}=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"reports")
    full,debug,samples=[read(k,ids) for k in ("ordinary","debug","samples")]
    events(full,BASIC,3,inputs)
    events(debug,DEBUG,2,inputs)
    require(full["library"]==debug["library"] and
            full["cases"]["main"]["input"]==debug["cases"]["main-debug"]["input"], "different program")
    sampled(samples,full,12)
    phases(full,BASIC)
    phases(debug,DEBUG)
    for child in (0,1):
        for phase in (s.EARLY,s.LATE):
            hist=histogram(samples,SOURCES,child,phase)
            print("sdktool",child,phase,sum(hist.values()),[(k[:44],v) for k,v in hist.most_common(8)])
    return full,debug,samples


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--creator",type=Path)
    cli.add_argument("--qt",type=Path)
    args=cli.parse_args()
    verify(args.creator,args.qt)
