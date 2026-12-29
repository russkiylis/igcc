#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline verification of compiler switches, instruction locations and linked CMake builds."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path

from check_trials import (HERE, RESULTS, COLD, LAB, TRANSFORM, digest, need, read, source, source_data,
                          probe_data, sha)
import check_apps as apps

SCRIPTS=("build","dwarf.mk","moc_utils.py","inject.py","probe.py","image.py","source_map.py","session_bench.py",
         "../layout/optimize","../../lab/cxx","../../lab/nested","../specializations/trial.mk")
UNITS={
    "pilot":("sdk",3,("normal","v4","verbose")),
    "sdk":("sdk",17,("normal","v4","terse")),
    "cpp":("cpp",20,("normal",)),
    "utils":("utils",79,("normal",)),
}
CMAKE={
    "pair":("pair","default"),
    "sessions":("balanced","default"),
    "checked":("checked","default"),
    "dwarf4":("checked","four"),
    "verbose":("checked","verbose"),
}


def inputs():
    return {k:digest((HERE/k).read_bytes()) for k in SCRIPTS}


def verify(combined=None):
    source(combined)
    info=json.loads((RESULTS/"identity.json").read_text())
    engine=info["cc1plus"]
    need(info["format"]==1 and info["parser"]==TRANSFORM and sha(engine) and
         info["before"]==COLD and engine not in (COLD,LAB["reference"],LAB["cc1plus"])
         and info["profile"]==LAB["editor_fdata"] and info["files"]==inputs(),"compiler build")
    expected=set(UNITS)|set(CMAKE)|{"locations"}
    need(set(info["reports"])==expected=={f.name[:-8] for f in RESULTS.glob("*.json.gz")},"missing trial")
    for k,want in info["reports"].items():
        need(digest(gzip.decompress((RESULTS/(k+".json.gz")).read_bytes()))==want,"changed trial "+k)
    matches,denied=source_data(read("locations"),engine)
    print(matches,"linked address and path checks,",denied,"guarded refusals")
    for name,args in UNITS.items():
        n,r=probe_data(read(name),COLD if name=="pilot" else engine,*args)
        print(name,n,"matched objects,",r,"guarded refusals")
    for name,args in CMAKE.items():
        apps.verify(read(name),engine,*args)
    need(len({read(name)["options"] for name in ("pair","sessions","checked")})==1,
         "different default CMake options")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--combined",type=Path,help="directory containing the lab3 parser.cc")
    verify(p.parse_args().combined)
