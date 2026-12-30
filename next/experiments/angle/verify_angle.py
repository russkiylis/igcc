#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the linked Qt Creator test, assembly, edits, headers and compiler identities."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from time_angle import a, src, HERE, ROOT, APP, LIB, ORDERS, scripts, need, digest, totals, edits, delta
from verify_pool import audit, LAB, CLIENT, PLAIN, pos, sha, compiler

RESULTS=HERE/"results"


def inputs(d,mode,jobs=2,extensions=None):
    ids=d["compiler"]
    trial=ids["angle"]["cc1plus"]
    need(d["format"]==1 and d["mode"]==mode and d["jobs"]==jobs and d["scripts"]==scripts()
         and d["archive"]==src.old.ARCHIVE_SHA and d["launcher"]==CLIENT and d["profile"]==a.PROFILE
         and d["lexical"]==digest(a.changed((ROOT/a.LEX).read_bytes())) and sha(d["original"])
         and sha(trial) and len({c["cc1plus"] for c in ids.values()}|{d["original"]})==5 and
         ids=={k:compiler(h) for k,h in (("gnu",PLAIN),("exp2",audit.REF),("lab5",LAB["cc1plus"]),
                                         ("angle",trial))},"compiler or recipe")
    runtime=a.assemble.contents()
    need({k:digest(v) for k,v in runtime.items()}==LAB["runtime"],"baseline runtime")
    expected=dict(LAB["runtime"],cc1plus=trial)
    expected["plan.py"]=digest(a.plan(runtime["plan.py"]))
    if extensions is not None:
        expected.update(extensions)
    need(d["runtime"]==expected and sha(d["options"]),"staged runtime")
    need(len(d["sources"])==104 and all(map(sha,d["sources"].values())) and
         d["sources"]["CMakeLists.txt"]==digest((HERE/"project.cmake").read_bytes()) and
         d["sources"]["probe.cpp"]==digest((HERE/"probe.cpp").read_bytes())
         and [k for k,_ in d["changes"]]==src.KEYS and all(sha(v) for _,v in d["changes"])
         and len({v for _,v in d["changes"]})==4,"sources")


def products(d):
    screen=d["mode"]=="screen"
    total=19 if screen else 48
    selected={Path(p).name for p in json.loads(src.REPORT.read_bytes())["commands"]}
    need(len(d["products"])==len(src.OBSERVED)==len(src.KEYS)+1,"step count")
    for i,p in enumerate(d["products"]):
        objects=p["objects"]
        need(len(objects)==total and selected|{"probe.cpp"}<=objects.keys()
             and all(sha(v["obj"]) and sha(v["deps"]) and pos(v["count"]) for v in objects.values())
             and sha(p["lib"]) and sha(p["app"]) and p["result"]==src.OBSERVED[i],"linked C++ artifacts")
        if not screen:
            need({"mocs_compilation.cpp","sharedmemory_unix.cpp","nodeinstanceserverinterface.cpp"}
                 <=objects.keys() and "sharedmemory_qt.cpp" not in objects,"Unix or moc commands")
        if i:
            delta(d["products"][i-1],p,src.KEYS[i-1])
    return total


def session(report,row,d,total):
    checked=d["mode"]=="check"
    need(report["check"] is checked and report["mode"]=="edit" and report["interactive"]
         and report["overlap"] and not report["keep"] and not report["guards"]
         and report["version"]==LAB["version"] and report["jobs"]==d["jobs"] and report["minimum"]==3
         and 0<report["close_ns"]<=row["close_ns"] and len(report["steps"])==5,"session options")
    events(report,row,d,total,checked)


def events(report,row,d,total,checked):
    for i,ev in enumerate(report["steps"]):
        launched=1 if i else total
        events=ev["events"]
        ok=[t for t in events if t["result"]=="shared"]
        need(ev["launched"]==launched==ev["direct"]+ev["served"] and ev["status"]==0
             and 0<ev["plan_ns"]<=ev["ns"]<=row["steps"][i]["ns"]
             and ev["reused_plan"]==bool(i) and len({e["id"] for e in events})==len(events)<=launched
             and Counter(e["result"] for e in events)==ev["results"] and "mismatch" not in ev["results"]
             and ev["verified"]==len(ok)*checked and len(ok)==ev["served"]
             and ev["reused"]==sum("setup_ns" not in e for e in ok),"compiler requests")
        for e in ok:
            need(type(e["slot"]) is int and 0<=e["slot"]<d["jobs"] and 0<e["trial_ns"]<=e["ns"]<=ev["ns"]
                 and ("check_ns" in e) is checked,"worker")
            if checked or e["mode"]=="single":
                need(e["object"] in {q["obj"] for q in d["products"][i]["objects"].values()},
                     "different emitted file")
        if i and ok:
            need(ev["served"]==1 and ok[0]["mode"]==("single" if row["side"]=="lab5" else "nested"),
                 "edited file route")


def validate(d,mode,jobs=2,extensions=None):
    inputs(d,mode,jobs,extensions)
    total=products(d)
    need([r["side"] for r in d["runs"]]==[s for group in ORDERS[mode] for s in group],"run order")
    steps(d,total,session,("lab5","angle"))


def steps(d,total,session_check,live_sides):
    jobs=d["jobs"]
    for row in d["runs"]:
        live=row["side"] in live_sides
        need(len(row["steps"])==len(d["products"]) and ("report" in row) is live and ("close_ns" in row) is live,
             "record length")
        if live:
            session_check(row["report"],row,d,total)
        for i,(t,p) in enumerate(zip(row["steps"],d["products"],strict=True)):
            edges=t["edges"]
            objects={src.KEYS[i-1]} if i else set(p["objects"])
            need(t["products"]==edits.fingerprint(p) and pos(t["ns"]) and set(edges)==objects|{LIB,APP}
                 and all(0<=start<=end for start,end in edges.values())
                 and edges[LIB][1]<=edges[APP][0]
                 and max(edges[f][1] for f in objects)<=edges[APP][0]
                 and edges[APP][1]*10**6<=t["ns"]+2*10**6,"build graph or product digest")
            mem=t["idle"]
            need(0<=mem["count"]<=jobs*2 and mem["pss_kib"]>=0
                 and (mem["pss_kib"]>0)==(mem["count"]>0) and (live or not mem["count"]),"idle RAM")


def metrics(d):
    result={}
    for key in ORDERS[d["mode"]][0]:
        rows=[r for r in d["runs"] if r["side"]==key]
        times=[totals(r) for r in rows]
        idle=median(max(t["idle"]["pss_kib"] for t in r["steps"]) for r in rows)
        result[key]=[*(round(median(t[i] for t in times)/1e9,3) for i in range(3)),round(idle/1024,1)]
    return result


def verify(archive=None):
    index=json.loads((RESULTS/"identity.json").read_text())
    need(set(index)==set(ORDERS)=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"all modes")
    common={}
    flags={}
    for mode,h in index.items():
        raw=gzip.decompress((RESULTS/(mode+".json.gz")).read_bytes())
        need(digest(raw)==h and not audit.PRIVATE.search(raw),"report hash")
        d=json.loads(raw)
        validate(d,mode)
        for k in ("compiler","original","runtime","changes","sources"):
            need(d[k]==common.setdefault(k,d[k]),"changed "+k)
        need(d["options"]==flags.setdefault(mode=="screen",d["options"]),"changed flags")
        print(mode,metrics(d))
    if archive:
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()/"inputs"
            need(common["sources"]==src.extract(archive,root),"input contents")
            _,changes=src.modifications(root)
            need(common["changes"]==[[k,digest(v)] for k,v in changes],"edit contents")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path)
    verify(p.parse_args().archive)
