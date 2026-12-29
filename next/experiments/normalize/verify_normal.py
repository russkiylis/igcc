#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Require exact object equality, and preserve the mismatch with a nested subtraction."""
from collections import Counter
import json

import correct
from correct import HERE,require
from predicate import plan
import check_bounds as first

RESULTS=HERE/"results"


def verify(mode,doc,previous):
    programs=correct.micro()
    first.metadata(doc,mode,correct.inputs(),programs)
    require(doc["plugin"]!=previous["plugin"],"unchanged plugin")
    counts=Counter()
    for name,c in doc["cases"].items():
        if mode=="small":
            first.program(c,name,programs[name],True)
        if name in previous["cases"]:
            ref=previous["cases"][name]
            require(all(c[k]==ref[k] for k in ("source","options","scanned","typed","functions")),
                    "different control")
            for a,b in zip(c["sites"],ref["sites"],strict=True):
                require(all(a[k]==b[k] for k in ("line","column","index","kind","changed","condition")),
                        "different change")
        for e in c["sites"]:
            same=first.sample(e,c)
            desc=e["condition"]
            require(same==((name,e["line"])!=first.ARITHMETIC),"unrecorded mismatch")
            if desc["decline"]:
                require(same and e["repaired"]==list(plan(desc["early"],desc["late"])),"bound repair")
                counts["repaired"]+=1
            else:
                require("repaired" not in e,"unexpected patch")
                counts["same" if same else "different"]+=1
    expected={"small":{"same":6,"repaired":12},"qt":{"same":9,"repaired":3,"different":1},
              "large":{"same":5}}
    require(dict(counts)==expected[mode],"changed trial outcome")
    return counts


def check():
    older=json.loads((first.RESULTS/"identity.json").read_bytes())
    pins=json.loads((RESULTS/"identity.json").read_bytes())
    require(set(pins)==set(older)=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"reports")
    all_plugins=set()
    for mode in pins:
        doc=first.read(RESULTS,mode,pins)
        all_plugins.add(doc["plugin"])
        counts=verify(mode,doc,first.read(first.RESULTS,mode,older))
        print(mode,dict(counts))
    require(len(all_plugins)==1,"plugin identity")


if __name__=="__main__":
    check()
