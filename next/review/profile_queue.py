#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Rank unreviewed definitions against the saved seven-input Qt profile."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import mean
import tarfile

HERE=Path(__file__).resolve().parent
PROFILE=HERE/"qt6-profile-ryzen.json.gz"
RECORD=HERE/"profile-index.json.gz"
RAW="c92995a730e16cc6ed3c5586f450cb8aee4146255b9bfbfe862f21a3bf3c1788"
PIN="7d01b7998d585e6b387bda1fb87d9c4558d866520b44022e6f1d7a9b8427c325"
CONTENT="c832566719cc787bb322d39e64b0fe65e886565ead983298c270cc41f45ff6d5"
# A raw match is only a hint. Do not collapse overloads, methods or templates.
NAME=re.compile(r"([A-Za-z_][A-Za-z_0-9]*)(?:\(.*\))?")
MACRO=re.compile(rb"([A-Z][A-Z_0-9]*)\s*\([^;{}]*\)\s*=\s*0\s*;")


def require(condition,message):
    if not condition:
        raise ValueError(message)


def labels(profile):
    result=defaultdict(list)
    for label in sorted({key for unit in profile for key in unit["counts"]}):
        m=NAME.fullmatch(label)
        if m:
            result[m[1]].append(label)
    return result


def profile():
    raw=gzip.decompress(PROFILE.read_bytes())
    require(sha256(raw).hexdigest()==PIN,"different profile")
    d=json.loads(raw)
    units=d["units"]
    require(len(units)==len({u["name"] for u in units})==7 and d["rounds"]==4
            and d["version"]=="16.2.0" and d["arch"]=="x86_64" and d["pch"] is False,"profile conditions")
    for u in units:
        require(len(u["runs"])==4 and sum(u["counts"].values())==sum(r["n"] for r in u["runs"])
                and u["counts"]["[outside]"]==sum(r["outside"] for r in u["runs"]),"sample accounting")
    return units


def looks_like_assignment(line,row):
    # Require the exact original source byte range, not a substring, to match.
    body=line.strip()
    match=MACRO.fullmatch(body)
    return bool(match and row[1]==row[2] and match[1].decode()==row[3] and sha256(body).hexdigest()==row[5])


def create(index,archive,units):
    import inventory
    require(inventory.digest(archive)==inventory.ARCHIVE,"expected pristine GCC 16.2")
    data=gzip.decompress((index/"definitions.tsv.gz").read_bytes())
    require(sha256(data).hexdigest()==RAW,"expected the archived ordering of definitions")
    names=labels(units)
    candidates=defaultdict(list)
    short=defaultdict(list)
    seen=Counter()
    for s in data.decode().splitlines():
        row=s.split("\t")
        path,start,end,name,flag,digest=row
        seen[digest]+=1
        if name in names:
            candidates[name].append(row)
        if start==end and name.isupper():
            short[path].append(row)
    assignments=[]
    with tarfile.open(archive,"r|xz") as stream:
        for entry in stream:
            name=entry.name.removeprefix("./").removeprefix("gcc-16.2.0/")
            if entry.isfile() and name in short:
                lines=stream.extractfile(entry).read().split(b"\n")
                for row in short.pop(name):
                    if looks_like_assignment(lines[int(row[1])-1],row):
                        assignments.append(row)
    require(not short,"missing source file")
    return dict(format=1,index=RAW,archive=inventory.ARCHIVE,profile=PIN,total=sum(seen.values()),
                unique=len(seen),repeated=sum(v>1 for v in seen.values()),assignments=sorted(assignments),
                candidates=dict(candidates))


def analyze(units,record,reviewed):
    matches=labels(units)
    groups=record["candidates"]
    skipped={tuple(row) for row in record["assignments"]}
    require(not reviewed.intersection(skipped),"a suspected macro assignment needs manual resolution")
    by_label={}
    for name,keys in matches.items():
        choices=groups.get(name,[])
        if len(keys)!=1 or len(choices)!=1:
            continue
        item=tuple(choices[0])
        # The sampled cc1plus links ggc-page.o. Its allocation function
        # has two conditional spellings, but our unpreprocessed index only
        # finds the underscored spelling in the driver's ggc-none.cc stub.
        if item[0]=="gcc/ggc-none.cc":
            continue
        if item[4]=="0" and item not in skipped:
            by_label[keys[0]]=item
    counts=Counter()
    sections=[]
    totals=Counter()
    for u in units:
        c=u["counts"]
        n=sum(c.values())
        counts.update(c)
        section=Counter(total=n,outside=c["[outside]"],linked=0,reviewed=0)
        for label,row in by_label.items():
            section["linked"]+=c.get(label,0)
            if row in reviewed:
                section["reviewed"]+=c.get(label,0)
        require(0<=section["reviewed"]<=section["linked"]<=n-section["outside"],"sample totals")
        totals.update(section)
        sections.append(dict(name=u["name"],**section))
    work=[]
    for label,key in by_label.items():
        fractions=[u["counts"].get(label,0)/s["total"] for u,s in zip(units,sections,strict=True)]
        work.append(dict(name=key[3],path=key[0],start=int(key[1]),end=int(key[2]),samples=counts[label],
                         inputs=sum(v>0 for v in fractions),equal=mean(fractions),reviewed=key in reviewed))
    return dict(total=dict(totals),units=sections,work=sorted(work,key=lambda x:(-x["samples"],x["name"])))


def check(record):
    summary=json.loads((HERE/"summary.json").read_bytes())
    require(record["format"]==1 and record["index"]==RAW and record["profile"]==PIN
            and record["archive"]==summary["archive"] and record["total"]==summary["inventory"]["definitions"]
            and 0<record["repeated"]<record["unique"]<record["total"],"inventory")
    for k,entries in record["candidates"].items():
        require(entries and all(len(r)==6 and r[3]==k and r[4] in ("0","1") for r in entries),"symbol entries")
    suspects=record["assignments"]
    require(len(suspects)==len(set(map(tuple,suspects))) and all(r[1]==r[2] and r[3].isupper()
            and r[4]=="0" for r in suspects),"assignment candidates")
    require([int(r[1]) for r in suspects if r[0]=="libcpp/directives.cc" and r[3]=="CPP_OPTION"]
            ==[3105,3113,3161,3174],"directives controls")


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path)
    p.add_argument("--inventory",type=Path)
    p.add_argument("--record",action="store_true")
    p.add_argument("--json",action="store_true")
    p.add_argument("--equal",action="store_true",help="weight each input equally")
    p.add_argument("--top",type=int,default=12)
    args=p.parse_args()
    if bool(args.inventory)!=bool(args.archive) or args.record and not args.inventory or args.top<0:
        p.error("use --inventory and --archive together, with a non-negative --top")
    units=profile()
    if args.inventory:
        fresh=create(args.inventory,args.archive,units)
        check(fresh)
        if args.record:
            raw=json.dumps(fresh,sort_keys=True,separators=(",",":")).encode()+b"\n"
            with RECORD.open("xb") as out:
                with gzip.GzipFile(filename="",fileobj=out,mode="wb",mtime=0) as f:
                    f.write(raw)
    payload=gzip.decompress(RECORD.read_bytes())
    require(sha256(payload).hexdigest()==CONTENT,"different profile index")
    stored=json.loads(payload)
    check(stored)
    if args.inventory:
        require(fresh==stored,"different index")
    reviewed={tuple(s.split("\t")[:6]) for s in (HERE/"notes.tsv").read_text().splitlines()[1:]}
    result=analyze(units,stored,reviewed)
    result["suspects"]=len(stored["assignments"])
    result["unique"]=stored["unique"]
    if args.json:
        print(json.dumps(result,sort_keys=True))
        return
    print("Distinct byte ranges by content",result["unique"],"assignment candidates",result["suspects"])
    print("Profile samples",result["total"],"uniquely matched names",len(result["work"]))
    queue=[v for v in result["work"] if not v["reviewed"]]
    if args.equal:
        queue.sort(key=lambda x:(-x["equal"],x["name"]))
    print("samples  mean share  inputs  next definition")
    for r in queue[:args.top]:
        print(f"{r['samples']:>7}  {r['equal']:>10.3%}  {r['inputs']:>4}/7  {r['path']}:{r['start']} {r['name']}")


if __name__=="__main__":
    main()
