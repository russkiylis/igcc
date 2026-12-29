#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reject an unchanged compile-time result even when a body was rewritten."""
import json
from case import HERE,FLAGS,CASES,inputs,require,digest
import verify_splice as sp
from verify_splice import raw,positive,sha,product

RESULTS=HERE/"results"


def validate(doc,ref,full):
    a,b=doc["plugins"]
    require(doc["format"]==1 and doc["full"] is full and doc["inputs"]==inputs() and
            doc["compiler"]==ref["compiler"] and a==ref["plugin"] and b!=a and sha(b),"compiler and inputs")
    require(set(doc["cases"])==(set(FLAGS) if full else {"c++20"}),"dialects")
    bad=refused=correct=0
    for version,items in doc["cases"].items():
        require(set(items)==set(CASES),"scenarios")
        for kind,rows in items.items():
            for row,guard in zip(rows,(False,True),strict=True):
                first,edited=row["before"],row["after"]
                product(first)
                product(edited)
                require(first["deps"]==edited["deps"] and first["obj"]!=edited["obj"]
                        and row["guard"] is guard and row["values"]==[27,13] and row["accepted"]==13,"reference")
                if guard and kind!="ordinary":
                    require(row["refused"] is True and row["locations"]==0 and
                            not ({"changed","output","candidate"}&row.keys()),"missing refusal")
                    refused+=1
                else:
                    candidate=row["output"]
                    product(candidate)
                    require(row["refused"] is False and row["locations"]==1 and positive(row["changed"]) and
                            candidate["deps"]==edited["deps"] and candidate["obj"]!=first["obj"],"edit missing")
                    if kind=="ordinary":
                        require(candidate==edited and row["candidate"]==13,"incorrect ordinary rebuild")
                        correct+=1
                    else:
                        require(candidate!=edited and row["candidate"]==27,"expected stale behavior")
                        bad+=1
    print("unchanged caller",bad,"guarded fallback",refused,"ordinary matches",correct)


if __name__=="__main__":
    pins=json.loads((RESULTS/"identity.json").read_bytes())
    require(set(pins)=={"pilot","full"}=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"records")
    for k in pins:
        data=raw(RESULTS,k)
        require(digest(data)==pins[k],"digest")
        validate(json.loads(data),sp.read("full"),k=="full")
