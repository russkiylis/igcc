#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the release CLI on the same nested QML inputs as the independent experiment."""
from collections import Counter
import gzip
import json
import re

from qml_package import HERE,ORDER,trial
from bench_paths import require,digest,input_id,show
from verify_paths import PLAIN,products,check_run,manifest

RESULTS=HERE/"qml/results"
PACKAGE=HERE/"results/package.json"


def paired(runs):
    for label in ("plain","default"):
        wins=Counter()
        for i in range(0,len(runs),3):
            part={r["side"]:r for r in runs[i:i+3]}
            elapsed=lambda key:[x["wall"] for x in part[key]["steps"]]
            for j,(old,new) in enumerate(zip(elapsed(label),elapsed("extended"),strict=True)):
                wins["edit" if j else "clean"]+=new<old
        print("lab5 wins vs",label,dict(wins),"of 6 clean builds and 24 edits")


def verify():
    meta=json.loads((RESULTS/"identity.json").read_bytes())
    expected=json.loads((trial.HERE/"results/identity.json").read_bytes())
    v=json.loads(PACKAGE.read_bytes())
    lab4=json.loads((trial.NEXT/"debug/results/identity.json").read_bytes())
    compilers={"plain":PLAIN,"exp2":lab4["reference"],"lab5":v["cc1plus"]}
    require(meta["format"]==1 and meta["package"]==input_id(PACKAGE) and
            set(ORDER)==set(meta["reports"])=={f.name[:-8] for f in RESULTS.glob("*.json.gz")},"coverage")
    for key,order in ORDER.items():
        raw=gzip.decompress((RESULTS/(key+".json.gz")).read_bytes())
        require(digest(raw)==meta["reports"][key] and not re.search(rb"/(?:home|tmp|work|Users)/|192\.168\.",raw),
                "report identity")
        d=json.loads(raw)
        require(d["jobs"]==2 and d["format"]==1 and d["mode"]==key and
                d["test"]==input_id(HERE/"qml_package.py") and d["entry"]==input_id(trial.NEXT/"launch/igcc-lab")
                and d["scripts"]==trial.scripts() and d["client"]==lab4["client"] and
                d["runtime"]=={k:v["runtime"][k+".py"] for k in ("planner","editor","session","routes")} and
                d["compiler"]=={k:dict(target="x86_64-linux-gnu",cc1plus=sha) for k,sha in compilers.items()},
                "tool identities")
        require(d["options"]==expected["options"] and d["changes"]==expected["changes"] and
                d["names"]==list(manifest())[:trial.COUNT] and
                [r["side"] for r in d["runs"]]==[s for row in order for s in row],"options and order")
        count=products(d["products"],d["names"],d["changes"])
        require(count==19,"object count")
        for r in d["runs"]:
            check_run(r,count,version=v["version"])
            if "report" in r:
                require(r["report"]["guards"] is False and r["report"]["keep"] is False,"default mode")
        print(key,count,"objects")
        show(d["runs"])
        if key=="release":
            paired(d["runs"])


if __name__=="__main__":
    verify()
