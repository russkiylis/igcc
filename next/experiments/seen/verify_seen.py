#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check raw clocks, alternate controls, compiler revisions and test inputs."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
import re

from time_seen import SPEC, BASIC, HERE, Path
import gxx_cases as g
import separate
import visit
from gxx_seen import EXTRA
from trials import digest, prefixes, require, show, tasks

RESULTS=HERE/"results"
REPORTS={"basic","gnu","separate","standalone"}
TOOLS=("build","terminal.inc","visit.py","visits.inc","gxx_seen.py","check_leaves.py","separate.py",
       "../gxx_cases.py","../specializations/trial.mk")
EMPTY=digest(b"")
ALT={"cpp2a/consteval-prop"+str(i)+".C" for i in (3,8,9,11)}
REFERENCE=json.loads((HERE.parents[1]/"launch/results/identity.json").read_text())
EXPECTED="x86_64-linux-gnu"


def sha(s):
    return isinstance(s,str) and re.fullmatch("[a-f0-9]{64}",s)


def positive(x):
    return type(x) is int and x>0


def compiler(hash_value):
    require(sha(hash_value),"invalid compiler id")
    return dict(cc1plus=hash_value,target=EXPECTED)


def read(k,ids):
    data=gzip.decompress((RESULTS/(k+".json.gz")).read_bytes())
    require(digest(data)==ids["reports"][k] and not re.search(rb"/(?:tmp|work|home|Volumes|Users)/",data),"raw result")
    doc=json.loads(data)
    require(doc["format"]==1,"format")
    exp2=compiler(REFERENCE["reference"])
    if k in ("basic","gnu"):
        require(doc["inputs"]==SPEC.identities() and doc["compiler"]==compiler(ids["trial"]["compiler"])
                and doc["reference"]==exp2,"instrumented toolchain")
    else:
        require(doc["compiler"]=={"exp2":exp2,"original":compiler(ids["native"]),
                "leaves":compiler(ids["leaves"]["compiler"])},"separate images")
    return doc


def counters(x):
    require(set(x)==set(SPEC.names) and all(type(y) is int and y>=0 for y in x.values())
            and x["adds"]>=x["duplicates"] and x["grows"]<=x["adds"] and x["sets"]>=x["resets"],"counts")


def products(p,labels,case=None):
    require(set(p)==set(labels),"control set")
    r=p["exp2"]
    require(type(r["status"]) is int and r["status"] in (0,1) and sha(r["deps"]) and sha(r["stderr"])
            and (sha(r["obj"]) if not r["status"] else r["obj"] is None and r["stderr"]!=EMPTY),"control")
    controls=[r]
    if case is not None and "repeats" in case:
        require(len(case["repeats"])==32 and sha(case["control_lines"]) and r["status"]==1,"unexpected control")
        controls+=case["repeats"]
    require(all(set(row)=={"status","stderr","obj","deps"} and sha(row["stderr"])
                and all(row[k]==r[k] for k in ("status","obj","deps")) for row in controls),"unstable outputs")
    require(all(row in controls for row in p.values()),"new diagnostic or product")
    if case is None:
        require(not r["status"] and r["stderr"]==EMPTY,"unexpected benchmark warning")
    return r["status"],len({row["stderr"] for row in controls}),len({row["stderr"] for row in p.values()})


def corpus(doc,separate_build,inputs):
    require(doc["gnu"]==g.GNU and len(doc["cases"])==218 and
            set(EXTRA)<=set(doc["cases"]),"GNU test list")
    if inputs:
        require(set(doc["cases"])==set(inputs),"test list changed")
    script=HERE/("check_leaves.py" if separate_build else "../gxx_cases.py")
    require(doc["script"]==digest(script.read_bytes()),"GNU script")
    names=(*separate.SIDES,"exp2") if separate_build else (*SPEC.sides,"count","exp2")
    totals=Counter()
    repeats={}
    for key,item in doc["cases"].items():
        require(sha(item["source"]) and item["flags"]==g.flags(key),"case arguments")
        if key in EXTRA or inputs:
            require(item["source"]==digest(EXTRA[key] if key in EXTRA else inputs[key]),"test content")
        if not separate_build:
            counters(item["counters"])
        status,known,seen=products(item["products"],names,item)
        totals[status]+=1
        totals["exact"]+=seen==1
        if "repeats" in item:
            repeats[key]=known
        if key in EXTRA:
            require(status==int(key in ("igcc/address.C","igcc/promotion.C")),"focused source")
    require(totals[0]==134 and totals[1]==84 and ALT<=set(repeats),"variant coverage")
    if not separate_build:
        require(set(repeats)==ALT and totals["exact"]==214,"observed diagnostic variants")
    print("separate" if separate_build else "single image",dict(totals),"baseline variants",repeats)


def timing(d,independent=False):
    require(d["jobs"]==1 and d["qt"]==tasks.PIN and
            d["sources" if independent else "archive"]==prefixes.ARCHIVE_SHA,"workload")
    if independent:
        require(d["script"]==digest((HERE/"separate.py").read_bytes()) and
                d["workload"]==SPEC.identities()["pass_cost/observe.py"],"separate script")
        names=separate.CASES
        labels=(*separate.SIDES,"exp2")
    else:
        names=BASIC
        labels=(*SPEC.sides,"count","exp2")
    require(set(d["cases"])==set(names) and d["rounds"]==8,"trial design")
    for key in names:
        item=d["cases"][key]
        products(item["products"],labels)
        require(sha(item["input" if independent else "source"]) and
                sha(item["flags" if independent else "options"]),"input")
        if not independent:
            counters(item["counters"])
            require(all(map(positive,item["counters"].values())),"policy not reached")
        rows=item["times"]
        require(len(rows)==d["rounds"],"missing round")
        for i,r in enumerate(rows):
            expected=separate.order(i) if independent else SPEC.order(i)
            require(r["order"]==expected,"unbalanced order")
            if independent:
                require(set(r)=={"order",*(s+"_"+k for s in expected for k in ("wall","cpu"))}
                        and all(positive(v) for k,v in r.items() if k!="order"),"paired clocks")
            else:
                require(set(r)=={"order",*expected} and all(set(r[s])=={"wall","cpu"}
                        and all(map(positive,r[s].values())) for s in expected),"trial clocks")
        if independent:
            separate.show(key,item)
        else:
            show(key,rows,SPEC.sides)


def verify(source=None,archive=None):
    info=json.loads((RESULTS/"identity.json").read_text())
    require(info["format"]==1 and set(info["reports"])==REPORTS=={p.name[:-8] for p in RESULTS.glob("*.json.gz")}
            and info["source"]==visit.PINS and info["profile"]==REFERENCE["profdata"]
            and info["files"]=={p:digest((HERE/p).read_bytes()) for p in TOOLS},"build recipe")
    if source:
        for mode in ("trial","leaves"):
            require(info[mode]["unit"]==digest(visit.generate(source,mode)),"patched source")
    inputs={**g.selected(archive),**EXTRA} if archive else None
    a,b,c,d=[read(k,info) for k in ("basic","separate","gnu","standalone")]
    require(a["unit"]==info["trial"]["unit"] and
            len({info[mode]["compiler"] for mode in ("trial","leaves")}|{info["native"],REFERENCE["reference"]})==4,
            "compiler separation")
    timing(a)
    timing(b,True)
    for k,v in a["cases"].items():
        require(v["source"]==b["cases"][k]["input"] and v["options"]==b["cases"][k]["flags"],"benchmark changed")
    corpus(c,False,inputs)
    corpus(d,True,inputs)
    require({k:(v["source"],v["products"]["exp2"]["status"]) for k,v in c["cases"].items()}==
            {k:(v["source"],v["products"]["exp2"]["status"]) for k,v in d["cases"].items()},"test sets differ")


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--source",type=Path)
    cli.add_argument("--gcc",type=Path)
    opt=cli.parse_args()
    verify(opt.source,opt.gcc)
