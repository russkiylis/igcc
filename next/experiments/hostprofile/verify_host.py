#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tie both BOLT generations to the same generic and x86-64-v3 compiler inputs."""
import json
import time_host as bench
from time_host import HERE, SIDES, SETS, require
import lineage
import sections
from verify_isa import check_layout, check_target, read, sha, v

RESULTS=HERE/"results"


def verify_lineage(trace,meta):
    profiles=trace["profiles"]
    expected=("generic","wide","generic_repeat","wide_repeat")
    require(trace["format"]==1 and trace["scripts"]==lineage.scripts() and set(profiles)==set(expected),
            "missing training records")
    for variant in expected:
        rec=profiles[variant]
        base=variant.split("_")[0]
        source=rec["source"]
        images=rec["tuned"]
        data=rec["merged"]
        inputs=meta["inputs"]
        require(rec["workers"]==(2 if variant=="generic" else 1) and len(rec["parts"])==4
                and len({p["raw"] for p in rec["parts"]})==4,"training inputs")
        for p in [*rec["parts"],data]:
            require(type(p["rows"]) is int and p["rows"]>0 and sha(p["raw"]) and sha(p["sorted"]),
                    "invalid training data")
        require(max(p["rows"] for p in rec["parts"])<=data["rows"]<=sum(p["rows"] for p in rec["parts"])
                and source==[inputs[base],inputs["fdata"],trace["scripts"]["../../tools/standard.cc"],
                             lineage.JSONCPP,data["raw"]]
                and len(images)==3 and images[:2]==[inputs[base],data["raw"]] and sha(images[2])
                and data["raw"]!=inputs["fdata"] and images[2]!=inputs[base],"training provenance")
        if base==variant:
            key=base+"_new"
            require(data["raw"]==inputs[key] and images[2]==meta["compiler"][key]
                    and rec["layout"]==meta["layout"][key],"wrong timed compiler")
        else:
            main=profiles[base]
            print(base,"repeat matches:",{k:rec["merged"][k]==main["merged"][k]
                                        for k in ("raw","sorted","rows")},
                  "image",rec["tuned"]==main["tuned"])
    check_layout({k+"_bolt":profiles[k+"_repeat"]["layout"] for k in ("generic","wide")})


def compare_training(meta,isa,plain):
    images=meta["compiler"]
    key=meta["inputs"]
    src=isa["compiler"]
    require(meta["format"]==1 and set(images)==set(SIDES) and len(set(images.values()))==4
            and all(map(sha,images.values())) and set(meta["layout"])==set(images),"images")
    require(images["generic_old"]==src["generic_bolt"]==plain["compiler"]["previous"]
            and src["generic"]==plain["inputs"]["original/cc1plus"] and images["wide_old"]==src["wide_bolt"],
            "changed reference images")
    require(sha(key["wide_new"]) and sha(key["generic_new"])
            and key==dict(isa["inputs"],generic=src["generic"],wide=src["wide"],
                          generic_new=key["generic_new"],wide_new=key["wide_new"])
            and len({key["generic_new"],key["wide_new"],key["fdata"]})==3,"training inputs")
    for variant in ("generic","wide"):
        require(meta["layout"][variant+"_old"]==isa["layout"][variant+"_bolt"],"different old profile")
    for family in ("old","new"):
        check_layout({k+"_bolt":meta["layout"][k+"_"+family] for k in ("generic","wide")})


def verify():
    meta=json.loads((RESULTS/"identity.json").read_bytes())
    comparison=json.loads((HERE.parent/"hostisa/results/identity.json").read_bytes())
    plain=json.loads((HERE.parent/"plain/results/identity.json").read_bytes())
    compare_training(meta,comparison,plain)
    require(set(meta["reports"])=={*SETS,"lineage","target","sections"}==
            {p.name[:-8] for p in RESULTS.glob("*.json.gz")},"all trials")
    trace=read(RESULTS,"lineage",meta)
    verify_lineage(trace,meta)
    sections.verify(read(RESULTS,"sections",meta),trace,meta)
    by_name=dict(zip(bench.old.SIDES,(meta["compiler"][k] for k in SIDES),strict=True))
    check_target(read(RESULTS,"target",meta),dict(compiler=by_name))
    rows={}
    control=v.released("separate")
    for group in SETS:
        d=read(RESULTS,group,meta)
        require(d["layout"]==meta["layout"],"layout changed")
        rows[group]=v.trial(d,meta,group,control,bench)
    bench.compare("original flags",rows["screen"]+rows["holdout"])


if __name__=="__main__":
    verify()
