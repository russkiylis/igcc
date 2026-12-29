#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify both the wrong exit code and the refusal with each spelling of always_inline."""
import json
from inline_body import FLAGS,HERE,MODES,hashes,require,digest
import verify_use as earlier
from verify_splice import raw,positive,product,sha

RESULTS=HERE/"results"


def check(d,full):
    base=json.loads(raw(earlier.RESULTS,"full"))
    require(d["format"]==1 and d["inputs"]==hashes() and d["full"] is full and
            d["compiler"]==base["compiler"] and d["plugins"][0]==base["plugins"][1] and
            len(set(d["plugins"]))==len(d["plugins"])==2 and sha(d["plugins"][1]),"provenance")
    require(set(d["cases"])==(set(FLAGS) if full else {"c++20"}),"dialects")
    good=bad=excluded=0
    for cases in d["cases"].values():
        require(set(cases)==set(MODES),"cases")
        for mode,pair in cases.items():
            forced=mode in {"scoped","force"}
            for row,guard in zip(pair,(False,True),strict=True):
                first,after=row["before"],row["after"]
                product(first)
                product(after)
                require(first["obj"]!=after["obj"] and first["deps"]==after["deps"]
                        and row["guard"] is guard and row["values"]==[27,13] and row["result"]==13,
                        "control or fallback")
                if forced and guard:
                    require(row["decision"]=="excluded" and row["locations"]==0 and
                            not {"candidate","changed","output"}.intersection(row),"forced copy admitted")
                    excluded+=1
                    continue
                trial=row["output"]
                product(trial)
                require(positive(row["changed"]) and row["locations"]==1 and
                        trial["obj"]!=first["obj"] and trial["deps"]==first["deps"],"unchanged body")
                if forced:
                    require(row["decision"]=="mismatch" and trial!=after and row["candidate"]==27,
                            "stale inlined decision not reproduced")
                    bad+=1
                else:
                    require(row["decision"]=="matched" and trial==after and row["candidate"]==13,
                            "ordinary call")
                    good+=1
    return good,bad,excluded


def verify():
    pins=json.loads((RESULTS/"identity.json").read_bytes())
    require(set(pins)=={"pilot","full"}=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"reports")
    plugins=None
    for name,total in (("pilot",1),("full",4)):
        data=raw(RESULTS,name)
        require(digest(data)==pins[name],"archive")
        doc=json.loads(data)
        if plugins is None:
            plugins=doc["plugins"]
        require(doc["plugins"]==plugins,"plugin identity")
        counts=check(doc,name=="full")
        require(counts==(4*total,2*total,2*total),"coverage")
        print(name,"ordinary matches, stale copies, declines",counts)


if __name__=="__main__":
    verify()
