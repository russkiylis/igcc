#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the same two x86 compiler builds under their respective fresh profiles."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"hostisa"))
import time_isa as old
from time_isa import digest, require, measure, save, SETS, layout

SIDES=("generic_old","wide_old","generic_new","wide_new")


def scripts():
    files=("time_host.py","isolate","repeat","../retrain/train","../layout/optimize","../../tools/standard.cc")
    return {**{"hostisa/"+k:v for k,v in old.scripts().items()},
            **{k:digest((HERE/k).read_bytes()) for k in files}}


def order(i):
    return [SIDES[(i+j)%4] for j in (0,1,3,2)]


def compare(name,rows):
    measure.compare(name,rows,(("generic_old","wide_old"),("generic_new","wide_new"),
                               ("generic_old","generic_new"),("wide_old","wide_new")))


def trial(root,o):
    old.supported(o)
    images=dict(generic_old=o.plain/"previous/cc1plus",wide_old=o.v3/"bolt/cc1plus",
                generic_new=o.plain/"current/cc1plus",wide_new=o.trained/"bolt/cc1plus")
    inputs=dict(old.inputs(o),generic_new=o.plain/"fresh/cpp.fdata",
                wide_new=o.trained/"fresh/cpp.fdata",generic=o.plain/"original/cc1plus",
                wide=o.v3/"cc1plus")
    report=measure.four(root,o,images,inputs,order,compare,scripts)
    report["layout"]={k:layout((v.parent/"optimize.log").read_text()) for k,v in images.items()}
    return report


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for key in ("work","plain","v3","trained","archive","qt","output"):
        p.add_argument(key,type=Path)
    p.add_argument("--kind",choices=SETS,required=True)
    o=p.parse_args()
    o.rounds=4 if o.kind=="optimized" else 8
    require(not o.output.exists(),"existing results")
    with TemporaryDirectory() as d:
        doc=trial(Path(d).resolve(),o)
    save(o.output,doc)
