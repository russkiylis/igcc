#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reconcile screened locations, changed inputs, and the two negative comparisons."""
import json

import measure_sites as trial
from measure_sites import HERE,NAMES,digest,prefixes,require,scripts,tasks
from verify_trials import released
from verify_splice import product,positive,raw,sha
import verify_use as earlier

RESULTS=HERE/"results"
LINES={"main":[86],"addkitoperation":[98,249],"findkeyoperation":[35,119,132,134],
       "getoperation":[34,137],"rmdeviceoperation":[39,82,84],"tasks":[167],
       "lexer":[],"messagemanager":[]}
DIFFERENT={"tasks","getoperation"}


def verify_sample(name,c):
    sample=c["sample"]
    ref,attempt=sample["control"],sample["output"]
    product(ref)
    product(attempt)
    require(sha(sample["source"]) and sample["source"]!=c["source"] and positive(sample["ordinary_ns"])
            and ref["deps"]==c["base"]["deps"]==attempt["deps"]
            and ref["obj"]!=c["base"]["obj"],"edited reference")
    different=name in DIFFERENT
    require((ref!=attempt)==different and sample["result"]==("different" if different else "matched"),
            "independent comparison")
    d=sample["trial"]
    fields=("plan_ns","parse_ns","worker_ns","join_ns","assembly_ns")
    require(all(positive(d[k]) for k in fields) and sum(d[k] for k in fields)<=d["ns"]
            and positive(d["rss_kib"]) and positive(d["faults"]),"recorded stages")
    first=c["candidates"][0]
    change,=d["changes"]
    require(d["through"]==change["index"]==first["index"] and d["lines"]==[first["line"]]
            and sha(change["old"]) and sha(change["new"]) and change["old"]!=change["new"]
            and sha(change["symbol"]) and 0<=change["start"]<change["end"]<=c["initial"]["bytes"]
            and 0<=change["trial_start"]<change["trial_end"],"first edited function")


def verify_one(d,attempt):
    previous=json.loads(raw(earlier.RESULTS,"full"))
    reference=released("separate")["cases"]
    require(d["format"]==1 and d["attempt"] is attempt and d["scripts"]==scripts()
            and d["archive"]==prefixes.ARCHIVE_SHA and d["tasks"]==tasks.PIN
            and d["compiler"]==previous["compiler"] and d["plugin"]==previous["plugins"][1],
            "compiler or pinned inputs")
    require(set(d["cases"])==set(NAMES)==set(LINES),"files")
    totals=[0,0,0]
    for name,c in d["cases"].items():
        ref=reference[name]
        require(ref["flags"]==c["original"] and ref["input"]==c["source"] and
                c["extra"]==["-O0","-g0"] and sha(c["options"]) and c["options"]!=c["original"],"source or flags")
        product(c["base"])
        info=c["initial"]
        require(positive(c["ordinary_ns"]) and positive(info["parent_rss_kib"]) and
                0<=info["preamble"]<info["bytes"] and
                sum(info[k] for k in ("setup_ns","worker_ns","assembly_ns"))<=info["ns"],"snapshot")
        sites=c["candidates"]
        require([x["line"] for x in sites]==LINES[name] and
                all(x["kind"]=="compare" and positive(x["column"]) and 1<=x["index"]<=info["functions"]
                    for x in sites) and 0<=info["bodies"]<=info["locations"]==len(sites)<=c["typed"]<=c["scanned"],
                "location selection")
        require(("sample" in c)==(attempt and bool(sites)),"sample count")
        if "sample" in c:
            verify_sample(name,c)
        for i,num in enumerate([c["scanned"],c["typed"],len(sites)]):
            totals[i]+=num
    require(totals==[25,15,13],"screen totals")


def verify():
    pins=json.loads((RESULTS/"identity.json").read_text())
    require(set(pins)=={"screen","edits"}=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"reports")
    groups={}
    for name in pins:
        data=raw(RESULTS,name)
        require(digest(data)==pins[name],"changed report")
        d=json.loads(data)
        verify_one(d,name=="edits")
        groups[name]=d["cases"]
    for key in NAMES:
        first,second=groups["screen"][key],groups["edits"][key]
        require(all(first[k]==second[k] for k in ("source","options","original","candidates","typed","scanned")),
                "edits do not follow independent screen")
    print("8 inputs, 25 syntactic edits, 15 typed, 13 mapped, 6 first edits, 4 matches, 2 object mismatches")


if __name__=="__main__":
    verify()
