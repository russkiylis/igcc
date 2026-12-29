#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recreate the search decisions and check each timed and rejected product."""
from argparse import ArgumentParser
import gzip
import json
import re
import tarfile

import aliases
import changes
import history
import reasons
import time_search as t
from reasons import HERE, Path, digest, require, prefixes

RESULTS=HERE/"results"
REF=json.loads((HERE.parents[1]/"launch/results/identity.json").read_text())
EMPTY=digest(b"")
MODES=("trace","directory","resolved")
CODE=("build","history.py","directory.inc","resolved.inc","reasons.py","changes.py","aliases.py","time_search.py","alias_app.py")
REPORTS={"reasons","messages","settings","changes","before","after","checked","resolved","cmake"}


def sha(s):
    return isinstance(s,str) and re.fullmatch(r"[0-9a-f]{64}",s)


def image(h):
    require(sha(h),"compiler fingerprint")
    return dict(cc1plus=h,target="x86_64-linux-gnu")


def artifact(x):
    return x["status"]==0 and sha(x["obj"]) and sha(x["deps"]) and x["stderr"]==EMPTY


def refused(x):
    return x==dict(status=125,stderr=digest(changes.CHANGED),obj=None,deps=None)


def number(n):
    return type(n) is int and n>0


def sources(archive):
    if not archive:
        return {}
    require(digest(archive.read_bytes())==prefixes.ARCHIVE_SHA,"Qt Creator archive")
    wanted={prefixes.TREE+"src/plugins/lua/bindings/"+k+".cpp":k for k in t.CASES}
    data={}
    with tarfile.open(archive,"r|gz") as src:
        for m in src:
            if m.isfile() and m.name in wanted:
                data[wanted.pop(m.name)]=src.extractfile(m).read()
    require(not wanted,"missing C++ file")
    return data


def refusals(doc):
    require(doc["source"]==prefixes.ARCHIVE_SHA and set(doc["cases"])==set(reasons.TARGETS),"refusal targets")
    main=doc["cases"]["main"]
    require(main["base"]==main["observed"] and main["base"]["ready"] and main["base"]["tokens"]==939326,
            "unaffected prefix")
    for k in t.CASES:
        r=doc["cases"][k]
        require(r["base"]==dict(ready=False,reason=None) and
                r["observed"]==dict(ready=False,reason=[3,1,16384,25,339,6015,434656]),"not the directory case")


def sessions(doc,probe,data,key,n):
    require(doc["archive"]==prefixes.ARCHIVE_SHA and set(doc["cases"])=={key},"session target")
    case=doc["cases"][key]
    original=probe["cases"][key]
    require(sha(case["input"]) and case["input"]==original["input"] and case["cut"]==original["cut"]
            and len(set(case["changes"]))==len(case["changes"])==n
            and all(map(sha,case["changes"])) and len(case["sessions"])==4,"edits")
    if data:
        text=data[key]
        require(digest(text)==original["input"] and t.focus.boundary(text)==case["cut"] and
                [digest(t.edit(text,key,i)) for i in range(1,n+1)]==case["changes"],"source replay")
    baseline=[x["product"] for x in case["sessions"][0]["direct"]]
    require(all(map(artifact,baseline)) and len({x["obj"] for x in baseline})==n,"distinct objects")
    for i,s in enumerate(case["sessions"]):
        require(s["order"]==["direct","prepared"][::1 if not i%2 else -1],"order")
        p=s["prefix"]
        require(number(p["rss_kib"]) and p["tokens"]>10000 and all(number(p["inputs"][k]) for k in
                ("dirs","hits","misses","path_bytes")),"header observations")
        for mode in s["order"]:
            rows=s[mode]
            require([r["product"] for r in rows]==baseline and all(number(r["compile_ns"]) and
                   (number(r["setup_ns"]) if j==0 and mode=="prepared" else r["setup_ns"]==0)
                   for j,r in enumerate(rows)) and
                   sum(r["setup_ns"]+r["compile_ns"] for r in rows)==s[mode+"_ns"],"artifacts or total time")
    t.summarize(key,case)


def guards(doc):
    require(set(doc["cases"])==set(changes.MODES),"guard coverage")
    for k,c in doc["cases"].items():
        require(c["lab"]==dict(ready=False,reason=None) and artifact(c["initial"]) and c["initial"]==c["base"]
                and c["history"]["misses"]>=1,"initial search")
        if k in ("body","sibling","unchanged"):
            require(c["after"]==c["direct"] and artifact(c["after"]) and
                    (c["base"]["obj"]!=c["after"]["obj"])==(k=="body"),"positive case")
        else:
            require(refused(c["after"]),"reused a stale prefix")
            if k.startswith("pch-"):
                require(c["new_prefix_refused"] is True,"PCH")
            elif k!="permission":
                require(artifact(c["direct"]) and c["fresh"]==c["direct"] and
                        (c["base"]["obj"]!=c["direct"]["obj"])==(k in ("higher","lower","new-header","new-link")),
                        "failed to recover")


def spellings(doc,old):
    require(set(doc["cases"])==set(aliases.MODES),"spelling coverage")
    for k,c in doc["cases"].items():
        changed=k in ("retarget","retarget-include-only","short-to-long","long-to-short")
        require(c["initial"]==c["before"] and c["direct"]==c["refreshed"] and
                all(artifact(c[m]) for m in ("initial","direct")) and
                all((c["before"][m]!=c["direct"][m])==changed for m in ("obj","deps")),"new header")
        expected=("stale" if old else "refused") if changed else "current"
        require(c["state"]==expected,"spelling decision")
        require(refused(c["trial"]) if expected=="refused" else c["trial"]==c["initial"],"wrong product")


def linked(doc,ids):
    require(doc["format"]==1 and doc["client"]==REF["client"] and doc["script"]==ids["build"]["alias_app.py"]
            and doc["original"]==image(REF["cc1plus"]) and doc["resolved"]==image(ids["resolved"]["compiler"]),
            "linked test toolchain")
    expected={}
    for label in ("original","resolved"):
        for check in (False,True):
            k=label+("-check" if check else "")
            old=label=="original"
            reason=("mismatch" if check else "shared") if old else "changed search"
            expected[k]=dict(check=check,initial=14,actual=42,observed=14 if old and not check else 42,
                             route={reason:1},status=int(old and check),served=3)
    require(doc["cases"]==expected,"wrong program result")


def verify(files=None,archive=None):
    ids=json.loads((RESULTS/"identity.json").read_text())
    require(ids["format"]==1 and ids["build"]=={p:digest((HERE/p).read_bytes()) for p in CODE}
            and ids["source"]==history.PIN and ids["profile"]==REF["profdata"]
            and set(ids["reports"])==REPORTS=={f.name[:-8] for f in RESULTS.glob("*.json.gz")},"identity")
    if files:
        for m in MODES:
            require(digest(history.generate(files.read_bytes(),m))==ids[m]["unit"],"transformation")
    lab=image(REF["cc1plus"])
    base=image(REF["reference"])
    def read(name,mode,script):
        raw=gzip.decompress((RESULTS/(name+".json.gz")).read_bytes())
        require(ids["reports"][name]==digest(raw) and not re.search(rb"/(?:Users|work|tmp|home|Volumes)/",raw),
                "report integrity")
        doc=json.loads(raw)
        expected=lab if mode=="lab" else image(ids[mode]["compiler"])
        require(doc["format"]==1 and doc["script"]==ids["build"][script+".py"] and doc.get("lab",lab)==lab and
                doc.get("engine",doc.get("trace"))==expected and doc.get("reference",doc.get("release",base))==base,
                "compiler or scenario")
        return doc
    probe=read("reasons","trace","reasons")
    refusals(probe)
    data=sources(archive)
    sessions(read("messages","directory","time_search"),probe,data,"messagemanager",6)
    sessions(read("settings","directory","time_search"),probe,data,"settings",3)
    sessions(read("resolved","resolved","time_search"),probe,data,"messagemanager",6)
    guards(read("changes","directory","changes"))
    guards(read("checked","resolved","changes"))
    spellings(read("before","lab","aliases"),True)
    spellings(read("after","resolved","aliases"),False)
    cmake=gzip.decompress((RESULTS/"cmake.json.gz").read_bytes())
    require(ids["reports"]["cmake"]==digest(cmake),"linked data")
    linked(json.loads(cmake),ids)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--files",type=Path,help="generated lab2 libcpp/files.cc")
    cli.add_argument("--creator",type=Path)
    o=cli.parse_args()
    verify(o.files,o.creator)
