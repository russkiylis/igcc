#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Confirm all cp_fold policies used the same C++ traversal and translation units."""
from argparse import ArgumentParser
import json
from pathlib import Path

from time_foldmap import HERE, SPEC, BASIC
from gxx_foldmap import TYPES, INVALID
from collect import stress
from replace import generate,visit
from trials import digest,require
from verify_trials import TRACK,MORE,corpus,evidence,trial,compiler,outputs

RESULTS=HERE/"results"
TOOLS=("build","replace.py","slots.inc","time_foldmap.py","exercise.cc","../specializations/trial.mk",
       "../seen/visit.py","../seen/terminal.inc","gxx_foldmap.py","../gxx_cases.py","../seen/gxx_seen.py",
       "../verify_trials.py","collect.py")


def counts(c,large=True):
    require(set(c)==set(SPEC.names) and all(type(n) is int and n>=0 for n in c.values()),"counters")
    require(c["queries"]==c["hits"]+c["misses"]+c["outside"]
            and c["outside"]>=c["outside_hits"] and c["stores"]==c["inserted"]+c["replaced"]+c["spilled"]
            and c["peak"]<=min(c["inserted"],1024) and bool(c["peak"])==bool(c["inserted"])
            and (not large or (c["peak"] and c["created"] and c["cleared"] and c["hits"]))
            and c["queries"]+c["stores"]<=c["probes"]<=4*(c["queries"]+c["stores"]),
            "invalid probe accounting")


def summary(k,c):
    print(k,"local hits",c["hits"],"misses",c["misses"],"queries",c["queries"],
          "spills",c["spilled"],"of",c["stores"],"clears",c["cleared"])


def verify(root=None):
    unit=generate(root) if root else None
    meta,d=evidence(RESULTS,TOOLS,visit.PINS,unit,("initial","more","gnu","gc"))
    trial(d["initial"],meta,SPEC,BASIC,counts,summary)
    trial(d["more"],meta,SPEC,MORE,counts,summary)
    corpus(d["gnu"],meta,SPEC,TYPES,INVALID,counts,"hits")
    spills=d["gnu"]["cases"]["igcc/spill.C"]["counters"]
    require(spills["spilled"] and spills["outside"],"spill path not reached")
    gc=d["gc"]
    data,inputs=stress()
    require(gc["format"]==1 and gc["compiler"]==compiler(meta["cc1plus"])
            and gc["reference"]==compiler(TRACK["reference"]) and gc["inputs"]==SPEC.identities()
            and gc["source"]==digest(data) and set(gc["cases"])==set(inputs),"GC trial")
    for key,flags in inputs.items():
        row=gc["cases"][key]
        require(row["flags"]==flags,"GC flags")
        counts(row["counters"],False)
        outputs(row["products"],SPEC.sides)
        summary(key,row["counters"])
    n={k:r["counters"]["created"] for k,r in gc["cases"].items()}
    print("cache creations",n)
    require(n["base"] and min(n["debug"],n["early"])>n["base"],"deletable cache not recreated")


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--source",type=Path)
    verify(cli.parse_args().source)
