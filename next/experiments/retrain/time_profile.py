#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cross two BOLT inputs with either a transferred or a separately recorded hot profile."""
from argparse import ArgumentParser
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"terminal"))
import measure
from measure import SETS,TOOL,digest,require,run,save


SIDES=("previous","leaves","control","matched")
FILES=("time_profile.py","train","../layout/train","../../tools/standard.cc",*("../terminal/"+k for k in measure.FILES))


def scripts():
    return {k:digest((HERE/k).read_bytes()) for k in FILES}


def order(i):
    return [SIDES[(i+j)%4] for j in (0,1,3,2)]


def compare(key,rows):
    measure.compare(key,rows,(("previous","leaves"),("previous","control"),("leaves","matched"),
                              ("control","matched"),("previous","matched")))


def layout(text):
    def count(pattern,optional=False):
        result=re.findall(pattern,text)
        require(len(result)==1 or (optional and not result),"bad optimization log")
        return int(result[0]) if result else 0
    return dict(profiled=count(r"(\d+) out of \d+ functions in the binary .*have non-empty execution profile"),
                skipped=count(r"(\d+) functions with profile could not be optimized",True),
                stale=count(r"BOLT-WARNING: (\d+) .*functions have invalid \(possibly stale\) profile",True),
                stale_samples=count(r"BOLT-WARNING: (\d+) out of \d+ samples in the binary .*invalid",True))


def trial(root,o):
    dirs={"previous":o.base/"previous","leaves":o.leaf/"bolt","control":o.out/"control","matched":o.out/"matched"}
    images={k:v/"cc1plus" for k,v in dirs.items()}
    same=images["previous"].read_bytes()==images["control"].read_bytes()
    if same:
        # There is no layout difference left to time. Include exp2 in the
        # fourth slot and keep the exact control in the third slot.
        p=run([TOOL,"-print-prog-name=cc1plus"],root)
        p.check_returncode()
        images["previous"]=Path(p.stdout.decode().strip())
    inputs=dict(original=o.base/"original/cc1plus",trial=o.leaf/"cc1plus",unit=o.leaf/"cp-gimplify.cc",
                fdata=o.fdata,control=o.out/"p0/cpp.fdata",matched=o.out/"p1/cpp.fdata")
    report=measure.four(root,o,images,inputs,order,compare,scripts)
    report["layout"]={k:layout((v/"optimize.log").read_text()) for k,v in dirs.items()}
    report["repeated"]=same
    report["transferred"]=digest((dirs["previous"]/"cc1plus").read_bytes())
    print(report["layout"],"exp2 as first control" if same else "four layouts")
    for k,v in dirs.items():
        files=[row.split("  ",1)[0] for row in (v/"tuned.sha256").read_text().splitlines()]
        require(files==[report["inputs"]["original" if k in ("previous","control") else "trial"],
                        report["inputs"][k if k in ("control","matched") else "fdata"],
                        report["transferred"] if k=="previous" else report["compiler"][k]["cc1plus"]],
                "profile-to-binary mapping")
    return report


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for name in ("base","leaf","out","fdata","archive","qt","output"):
        p.add_argument(name,type=Path)
    p.add_argument("--kind",choices=SETS,required=True)
    opts=p.parse_args()
    opts.rounds=4 if opts.kind=="optimized" else 8
    require(not opts.output.exists(),"existing report")
    with TemporaryDirectory() as d:
        doc=trial(Path(d).resolve(),opts)
    save(opts.output,doc)
