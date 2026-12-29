#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Require the same Qt sites as before, fresh references and the exact subtraction cases."""
from collections import Counter
import json
from pathlib import Path

import change
import edge_programs as edge
from change import HERE,require,inputs,digest,transform
import verify_normal as earlier
from verify_normal import first,plan

RESULTS=HERE/"results"
FOLDED={"positive","negative","int_max","unsigned_input"}
MINIMA={"wrap_min","unsigned_zero"}


def check_edges(doc):
    require(doc["script"]==digest(Path(edge.__file__).read_bytes()) and
            set(doc["cases"])==set(edge.TESTS),"edge fixtures")
    for name,c in doc["cases"].items():
        test=edge.TESTS[name]
        src=edge.program(test)
        edit,=[e for e in first.scan(src,{}) if e.line==11]
        e,=c["sites"]
        require(c["source"]==digest(src) and e["changed"]==digest(transform(src,edit)) and
                c["flags"]==["-std=c++20","-g0","-O0"]+([test[-1]] if test[-1] else []),"edge source")
        first.product(c["base"])
        require(first.sample(e,c) and e["collapse"]==(name in FOLDED) and
                e["return_codes"]==([27,27,27] if name in MINIMA else [13,27,27]),"signedness or execution")
    print("edges",len(doc["cases"]))


def check_qt(mode,doc,prior):
    is_qt=mode=="qt"
    groups=prior["cases"] if is_qt else {"getoperation","getoperation-fwrapv"}
    require(set(doc["cases"])==set(groups),"coverage")
    counts=Counter()
    for name,c in doc["cases"].items():
        key,_,flag=name.partition("-")
        old=prior["cases"][key]
        require(c["source"]==old["source"] and (c["options"]==old["options"])==(not flag)
                and c["extra"]==["-O0","-g0"]+(["-"+flag] if flag else []),"source and command")
        first.product(c["before"])
        expected=[s for s in old["sites"] if is_qt or (key,s["line"])==first.ARITHMETIC]
        for e,o in zip(c["sites"],expected,strict=True):
            require(all(e[k]==o[k] for k in ("line","column","kind","changed","condition","index")),
                    "different expression or transformation")
            require(first.sample(e,dict(source=c["source"],base=c["before"],functions=old["functions"])),
                    "candidate differs from independent full object or dependency file")
            # Temporary directory names may be embedded in dependencies and in Qt assertions.
            # Always compare those within a run, in the exact same directory.
            if not flag and key!="tasks":
                require(e["ordinary"]["obj"]==o["ordinary"]["obj"]
                        and c["before"]["obj"]==old["base"]["obj"],"changed control object")
            target=(key,e["line"])==first.ARITHMETIC
            require(e["collapse"] is (target and not flag) and (o["status"]=="different")==target,
                    "unexpected change or missed regression")
            d=e["condition"]
            if d["decline"]:
                require(e["repaired"]==list(plan(d["early"],d["late"])),"literal")
                counts["bound"]+=1
            else:
                require("repaired" not in e,"unexpected literal")
                counts["subtraction" if e["collapse"] else "unchanged rule"]+=1
    wanted=9 if is_qt else 1
    require(counts==Counter({"bound":3 if is_qt else 0,"subtraction":1,"unchanged rule":wanted}),
            "coverage of rules")
    print(mode,dict(counts))


def verify():
    pins=json.loads((RESULTS/"identity.json").read_bytes())
    require(set(pins)=={"offset","qt","edges"}=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"reports")
    ref=first.read(earlier.RESULTS,"qt",json.loads((earlier.RESULTS/"identity.json").read_bytes()))
    signatures=set()
    for name in pins:
        d=first.read(RESULTS,name,pins)
        require(d["format"]==1 and d["mode"]==name and d["inputs"]==inputs() and
                d["compiler"]==ref["compiler"] and first.sha(d["plugin"]) and
                d["plugin"]!=ref["plugin"],"identity")
        signatures.add(d["plugin"])
        if name=="edges":
            check_edges(d)
        else:
            require(d["archive"]==ref["archive"] and d["tasks"]==ref["tasks"],"archives")
            check_qt(name,d,ref)
    require(len(signatures)==1,"plugin changed")


if __name__=="__main__":
    verify()
