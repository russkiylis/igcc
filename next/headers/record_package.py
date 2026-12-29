#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Record stage and object hashes from a release and an independent empty tree."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"experiments/reproduce"))
from compare import native, options, sha, NATIVE

TOOLS={"native":NATIVE, "watch":"watch2", "edit":"edit1", "debug":"dwarf1",
       "guards":"headers1", "layout":"headers1/bolt"}
SCRIPTS=("isolate","repeat","record_package.py","../experiments/reproduce/compare.py")
DEB="igcc-lab_0.5.1~lab5_amd64.deb"


def measure(tree,package):
    objects=native(tree)
    if not objects:
        raise ValueError("no native objects")
    manifest=json.dumps(objects,sort_keys=True,separators=(",",":")).encode()
    return dict(compiler={k:sha(tree/v/"cc1plus") for k,v in TOOLS.items()},
                count=len(objects),objects=sha256(manifest).hexdigest(),
                options=sha256(options(tree)[0]).hexdigest(),package=sha(package/DEB))


def record(tree,package,second):
    a=measure(tree,package)
    b=measure(second/"work",second/"work/dist")
    if a!=b:
        raise ValueError("builds differ in "+", ".join(k for k in a if a[k]!=b[k]))
    return dict(format=1,original=a,repeat=b,scripts={k:sha(HERE/k) for k in SCRIPTS},
                archive=sha(package/"release"/(DEB.replace("~",".")[:-4]+"_source.tar.xz")),
                source_files=len((second/"src/SHA256SUMS").read_text().splitlines()))


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for field in ("tree","package","second","output"):
        p.add_argument(field,type=Path)
    o=p.parse_args()
    result=record(o.tree,o.package,o.second)
    with o.output.open("x") as f:
        json.dump(result,f,indent=2,sort_keys=True)
        f.write("\n")
    print(result["source_files"],"inputs,",result["repeat"]["count"],"objects,",
          len(TOOLS),"compilers and the deb match")
