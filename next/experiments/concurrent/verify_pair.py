#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check compiler identity, matched changed functions, output parity, and overlap accounting."""
from collections import Counter
import json

from time_pair import HERE, GNU, SIDES, digest, order, require, scripts, summary
import verify_splice as parent
from verify_splice import positive, product, raw, sha

RESULTS=HERE/"results"


def concurrent(row):
    clocks=("ns","parse_start","parse_ns","plan_ns","worker_ns","join_ns","assembly_start",
            "assembly_ns","overlap_ns","rss_kib","faults")
    require(all(positive(row[k]) for k in clocks),"nonpositive concurrent phase")
    start=row["assembly_start"]
    end=start+row["assembly_ns"]
    fresh=row["parse_start"]
    parsed=fresh+row["parse_ns"]
    require(row["plan_ns"]+row["worker_ns"]+row["join_ns"]<=start and
            0<=row["ns"]-max(end,parsed)<10000000 and
            row["overlap_ns"]==min(parsed,end)-max(start,fresh),"unexpected overlap")


def validate(d,reference,full,protected=False):
    plugin=reference["plugin"]
    expected=["gnu","exp2","retain"]
    if protected:
        from time_safe import guard_inputs
        from verify_use import RESULTS as baseline
        pins=json.loads((baseline/"identity.json").read_bytes())
        record=raw(baseline,"full")
        require(digest(record)==pins["full"] and d["guard"]==guard_inputs() and
                d["eligible"]==[403,512] and "fallback" not in d,"guarded trial")
        orig,plugin=json.loads(record)["plugins"]
        require(orig==reference["plugin"] and plugin!=orig,"protected plugin")
        expected=["retain","gnu","exp2"]
    else:
        require("guard" not in d and "eligible" not in d,"unexpected selection")
    require(d["format"]==1 and d["full"] is full and d["pch"] is False and d["concurrent_jobs"]==2 and
            d["serial_jobs"]==1 and d["scripts"]==scripts() and d["gnu"]==dict(reference["compiler"],cc1plus=GNU)
            and d["plugin"]==plugin and all(d[k]==reference[k] for k in ("archive","options","compiler"))
            and positive(d["close_ns"]),"runner inputs")
    baseline=d["base"]
    old=reference["base"]
    first=baseline["retain"]
    require(baseline["order"]==expected and baseline["source"]==old["source"]
            and all(first[k]==old["retain"][k] for k in ("functions","locations","bodies","bytes"))
            and sum(first[k] for k in ("setup_ns","worker_ns","assembly_ns"))<=first["ns"]
            and positive(first["parent_rss_kib"]) and sha(first["assembly"]),"initial compilation")
    output=baseline["gnu"]["output"]
    product(output)
    require(all(baseline[k]["output"]==output and positive(baseline[k]["ns"]) for k in baseline["order"]),
            "initial mismatch")
    rows=d["rounds"]
    require(len(rows)==(4 if full else 1),"rounds")
    orig=reference["rounds"][0]
    expected=rows[0]["gnu"]["output"]
    product(expected)
    require(expected["deps"]==output["deps"] and expected["obj"]!=output["obj"],"change not compiled")
    if full:
        pairs=Counter(p for r in rows for p in zip(r["order"],r["order"][1:]))
        require(len(pairs)==12 and set(pairs.values())=={1},"unbalanced predecessors")
    for i,row in enumerate(rows):
        require(row["order"]==order(i) and row["source"]==orig["source"],"unexpected variant")
        for k in SIDES:
            t=row[k]
            require(t["output"]==expected and positive(t["ns"]),"output mismatch")
            if k in ("gnu","exp2"):
                continue
            require(all(t[x]==orig["splice"][x] for x in ("changes","lines","through")) and
                    (sha(t["assembly"]) if i==0 else "assembly" not in t),"body or check")
            if k=="concurrent":
                concurrent(t)
            else:
                parts=("parse_ns","plan_ns","worker_ns","join_ns","assembly_ns")
                require(all(positive(t[p]) for p in parts) and
                        0<=t["ns"]-sum(t[p] for p in parts)<10000000,"serial clocks")
        require(row["serial"].get("assembly")==row["concurrent"].get("assembly"),"assembly mismatch")
    summary(rows)


def read(kind):
    pins=json.loads((RESULTS/"identity.json").read_bytes())
    require(set(pins)=={"pilot","safe-pilot","safe-full"}=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"reports")
    data=raw(RESULTS,kind)
    require(digest(data)==pins[kind],"report digest")
    return json.loads(data)


if __name__=="__main__":
    ref=parent.read("full")
    for kind in ("pilot","safe-pilot","safe-full"):
        validate(read(kind),ref,kind=="safe-full",kind!="pilot")
