# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify four matched policies plus independent release and instrumented controls."""
from collections import Counter
import json
from pathlib import Path
from statistics import median
import sys

import gxx_cases as g
from trials import BASE, digest, prefixes, require, show, tasks
sys.path[:0]=[str(BASE/"ira"),str(BASE/"seen")]
from verify_ira import TRACK, clocks, compiler, outputs, read
import verify_seen as original

MORE=("main-debug","findkeyoperation","getoperation","rmdeviceoperation","messagemanager")
SEEN=BASE/"seen/results"


def released(key):
    return original.read(key,json.loads((SEEN/"identity.json").read_text()))


def trial(d,info,spec,names,counts,summary,rounds=8):
    ref=released('separate')
    require(d["format"]==1 and d["jobs"]==1 and d["qt"]==tasks.PIN and d["archive"]==prefixes.ARCHIVE_SHA
            and d["compiler"]==compiler(info["cc1plus"]) and d["reference"]==compiler(TRACK["reference"])
            and d["unit"]==info["unit"] and d["inputs"]==spec.identities(),"compiler or experiment inputs")
    require(d["rounds"]==rounds and set(d["cases"])==set(names),"rounds or names")
    total=[]
    for k in names:
        case=d["cases"][k]
        control=ref["cases"][k]
        require((case["source"],case["options"])==(control.get("source",control.get("input")),control.get("options",control.get("flags"))),"workload")
        outputs(case["products"],spec.sides)
        rows=case["times"]
        clocks(rows,spec,rounds)
        c=case["counters"]
        counts(c)
        show(k,rows,spec.sides)
        summary(k,c)
        total.extend(rows)
    for mode in spec.sides[1:]:
        ratios=[r[mode]["wall"]/r["normal"]["wall"] for r in total]
        print(f"{mode} {median(ratios)-1:+.3%} {sum(x<1 for x in ratios)}/{len(ratios)}")


def corpus(doc,meta,spec,types,invalid,counts,hit_key):
    known=released("gnu")["cases"]
    require(doc["format"]==1 and doc["gnu"]==g.GNU and doc["inputs"]==spec.identities()
            and doc["compiler"]==compiler(meta["cc1plus"]) and doc["reference"]==compiler(TRACK["reference"])
            and doc["script"]==digest(Path(g.__file__).read_bytes()),"test runner")
    require(set(doc["cases"])==set(known)|set(types) and not set(types)&set(known) and set(invalid)<=set(types),"C++ coverage")
    totals=Counter()
    for key,item in doc["cases"].items():
        counts(item["counters"],False)
        status,baseline,trials=original.products(item["products"],(*spec.sides,"count","exp2"),item)
        if key in types:
            source,expected=digest(types[key]),int(key in invalid)
        else:
            source,expected=known[key]["source"],known[key]["products"]["exp2"]["status"]
        require(item["source"]==source and item["flags"]==g.flags(key) and status==expected,
                "test input, dialect or status")
        totals["objects" if not status else "errors"]+=1
        totals["same_stderr"]+=trials==1
        totals["varying_control"]+=baseline>1
        totals["with_hits"]+=int(item["counters"][hit_key]>0)
    require(totals["with_hits"]>0,"no coverage")
    print("C++ tests",dict(totals))


def evidence(folder,tools,source,unit,names):
    meta=json.loads((folder/"identity.json").read_text())
    require(meta["format"]==1 and meta["source"]==source and meta["profile"]==TRACK["profdata"]
            and meta["cc1plus"]!=TRACK["reference"] and
            meta["files"]=={k:digest((folder.parent/k).read_bytes()) for k in tools},"identity")
    if unit is not None:
        require(meta["unit"]==digest(unit),"generated translation unit")
    require(set(meta["reports"])==set(names)=={p.name[:-8] for p in folder.glob("*.json.gz")},"record list")
    return meta,{k:read(folder/(k+".json.gz"),meta["reports"][k]) for k in names}
