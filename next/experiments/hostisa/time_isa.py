#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time x86-64 and x86-64-v3 host programs before and after BOLT. Keep target options fixed."""
from argparse import ArgumentParser
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent/k) for k in ("terminal","retrain")]
import measure
from measure import SETS,digest,require,run,save
from time_profile import layout

SIDES=("generic","wide","generic_bolt","wide_bolt")
FILES=("isolate","host","time_isa.py","../../headers/isolate",
       "../../lab/prepare","../../tools/tune","../retrain/time_profile.py",
       *("../terminal/"+f for f in measure.FILES))


def scripts():
    return {k:digest((HERE/k).read_bytes()) for k in FILES}


def order(i):
    return [SIDES[(i+j)%4] for j in (0,1,3,2)]


def compare(name,rows):
    measure.compare(name,rows,(("generic","wide"),("generic","generic_bolt"),
                               ("wide","wide_bolt"),("generic_bolt","wide_bolt")))


def widened(data):
    old=b"-march=x86-64 -mtune=generic"
    require(old in data and b"-march=x86-64-v3" not in data,"wrong baseline")
    return data.replace(old,b"-march=x86-64-v3 -mtune=generic")


def inputs(o):
    return dict(flags=o.work/"native/optimized/gcc/checksum-options",tuned=o.v3/"checksum-options",
                recipe=o.v3/"recipe",fdata=o.work/"bundle/profiles/cc1plus.fdata",
                profdata=o.work/"native/compiler.profdata")


def images(o):
    return dict(generic=o.plain/"original/cc1plus",wide=o.v3/"cc1plus",
                generic_bolt=o.plain/"previous/cc1plus",wide_bolt=o.v3/"bolt/cc1plus")


def supported(o):
    subprocess.run([o.v3/"check-host"],check=True,timeout=5)
    data=inputs(o)
    require(widened(data["flags"].read_bytes())==data["tuned"].read_bytes() and
            widened((HERE/"../../tools/tune").read_bytes())==data["recipe"].read_bytes(),
            "different tuning or compiler flags")


def trial(root,o):
    supported(o)
    result=measure.four(root,o,images(o),inputs(o),order,compare,scripts)
    result["layout"]={k:layout((v.parent/"optimize.log").read_text()) for k,v in images(o).items()
                      if k.endswith("_bolt")}
    return result


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for key in ("work","plain","v3","archive","qt","output"):
        p.add_argument(key,type=Path)
    p.add_argument("--kind",choices=SETS,required=True)
    args=p.parse_args()
    args.rounds=4 if args.kind=="optimized" else 8
    require(not args.output.exists(),"new output")
    with TemporaryDirectory() as d:
        report=trial(Path(d).resolve(),args)
    save(args.output,report)
