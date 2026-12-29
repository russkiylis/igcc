#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the isolated program returns and all changes against independent full compiles."""
from collections import Counter
import json
import re

import observe_bounds as obs
from observe_bounds import HERE,digest,require,sites,changed_code,CODES,incompatible
from verify_sites import RESULTS as OLD,positive,product,raw,sha,LINES
from find_sites import scan,transform,CHANGE

RESULTS=HERE/"results"
LITERALS={("getoperation",34),("addkitoperation",249),("tasks",167)}
ARITHMETIC=("getoperation",137)


def read(folder,name,hashes):
    data=raw(folder,name)
    require(digest(data)==hashes[name],"report digest")
    return json.loads(data)


def paired(entry,signature):
    require(entry["source"]==signature["source"] and entry["options"]==signature["options"] and
            entry["typed"]==signature["typed"] and entry["scanned"]==signature["scanned"],"job mismatch")
    require([{k:s[k] for k in ("line","column","index","kind")} for s in entry["sites"]]
            ==signature["candidates"],"different positions")
    if "sample" in signature:
        require(entry["sites"][0]["changed"]==signature["sample"]["source"],"first changed source")


def expression(e):
    d=e["condition"]
    if e["kind"]=="member":
        require(d=={"decline":False},"member trace")
        return
    early,late=d["early"],d["late"]
    require(e["kind"]=="compare" and len(early)==len(late)==3 and
            early[0] in CODES.values() and late[0] in CODES.values() and
            all(re.fullmatch(r"\d+[su]:(?:#(?:-?\d+|wide)|[a-z_]+)",x)
                for x in (*early[1:],*late[1:])),"operand record")
    op={v:k for k,v in CODES.items()}[early[0]]
    require(d["inferred"]==changed_code(early[0],CODES[CHANGE[op]],late[0])
            and d["decline"] is incompatible(early,late),"lowering")


def sample(e,c):
    require(0<e["index"]<=c["functions"] and positive(e["column"]) and positive(e["line"])
            and positive(e["reference_ns"]) and sha(e["changed"]) and e["changed"]!=c["source"],"location")
    expression(e)
    product(e["ordinary"])
    product(e["candidate"])
    require(positive(e["ns"]) and e["through"]==e["index"] and
            e["ordinary"]["deps"]==e["candidate"]["deps"]==c["base"]["deps"] and
            e["ordinary"]["obj"]!=c["base"]["obj"],"artifact or timing")
    same=e["ordinary"]==e["candidate"]
    require(e["status"]==("same" if same else "different"),"trial decision")
    return same


def program(c,key,data,corrected):
    e,=c["sites"]
    edit,=scan(data,{})
    require(c["source"]==digest(data) and e["changed"]==digest(transform(data,edit)) and
            (e["line"],e["column"])==(edit.line,edit.column),"program bytes")
    op=key.split(":")[1]
    require(e["condition"]["early"][0]==CODES[op.encode()],"operator")
    first=27 if op in ("==","<=",">=") else 13
    after=40-first
    wrong=not corrected and op in ("<",">=")
    require(e["return_codes"]==[first,after,first if wrong else after],"execution")


def metadata(doc,mode,source,programs):
    original=json.loads(raw(OLD,"edits"))
    require(doc["format"]==1 and doc["mode"]==mode and doc["compiler"]==original["compiler"] and
            doc["tasks"]==original["tasks"] and doc["archive"]==original["archive"] and
            doc["inputs"]==source and sha(doc["plugin"]),"provenance")
    expected={"small":set(programs),"qt":set(LINES),"large":{"settings"}}
    require(set(doc["cases"])==expected[mode],"file list")
    for key,c in doc["cases"].items():
        product(c["base"])
        require(positive(c["ns"]) and positive(c["functions"]) and sha(c["source"]) and sha(c["options"])
                and len(c["sites"])<=c["typed"]<=c["scanned"],"control input")
        if mode=="qt":
            paired(c,original["cases"][key])


def verify(mode,d):
    programs=obs.micro()
    metadata(d,mode,obs.inputs(),programs)
    counts=Counter()
    for key,c in d["cases"].items():
        if mode=="small":
            program(c,key,programs[key],False)
        for e in c["sites"]:
            same=sample(e,c)
            desc=e["condition"]
            require(e["accepted"] is (same and not desc["decline"]),"unsafe publication")
            counts[e["status"]]+=1
            if mode=="qt":
                ident=key,e["line"]
                require(desc["decline"]==(ident in LITERALS) and
                        same==(ident not in LITERALS|{ARITHMETIC}),"Qt regressions")
    expected={"small":{"same":4,"different":8},"qt":{"same":9,"different":4},"large":{"same":5}}
    require(dict(counts)==expected[mode],"changed trial outcome")
    if mode=="large":
        require([s["line"] for s in d["cases"]["settings"]["sites"]]==[403,506,508,510,512],
                "heavy edit sites")
    return counts


def all_cases():
    pins=json.loads((RESULTS/"identity.json").read_bytes())
    require(set(pins)=={"small","qt","large"}=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"reports")
    signatures=set()
    for name in pins:
        doc=read(RESULTS,name,pins)
        signatures.add(doc["plugin"])
        counts=verify(name,doc)
        print(name,dict(counts))
    require(len(signatures)==1,"different plugins")


if __name__=="__main__":
    all_cases()
