#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare three lab4 build trees, retaining hashes and counts only."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from pathlib import Path
import json

HERE=Path(__file__).resolve().parent
STAGES=("native","watch","edit","debug","layout","package")
NATIVE="native/optimized/gcc"
PREPARED=("watch2","edit1","dwarf1","dwarf1/bolt","debug-p1")
DEFAULT=("watch","combined","debug","bolt","dist")
PACKAGE="igcc-lab_0.5.1~lab4_amd64.deb"
SCRIPTS=("lab4","isolate","compare.py")


def sha(path):
    with path.open("rb") as file:
        return file_digest(file,"sha256").hexdigest()


def options(directory):
    stored=(directory/NATIVE/"checksum-options").read_bytes()
    match=b"/native/compiler.profdata"
    prefix=stored.split(b"-fprofile-use=",1)[1].split(match,1)[0]
    if not (prefix.startswith(b"/") and b" " not in prefix and stored.count(prefix+b"/native/")>=2):
        raise ValueError("unexpected profile or cache options")
    return stored,stored.replace(prefix+b"/native/",b"<base>/native/")


def native(directory):
    root=directory/NATIVE
    return {str(f.relative_to(root)):sha(f) for f in root.rglob("*.o") if f.is_file()}


def compare(original,ordinary,repeat):
    result={}
    dirs=[original,ordinary,repeat]
    sets=[native(r) for r in dirs]
    common=sorted(set.intersection(*(set(d) for d in sets)))
    if len(common)<700:
        raise ValueError("missing object files")
    for name,folder,parts,obj in zip(("release","ordinary","fixed"),dirs,
            (PREPARED,DEFAULT,PREPARED),sets,strict=True):
        files=[folder/x/"cc1plus" for x in (NATIVE,*parts[:-1])]+[folder/parts[-1]/PACKAGE]
        raw,normalized=options(folder)
        changed=[k for k in common if obj[k]!=sets[0][k]]
        if set(changed)-{"cc1-checksum.o","cc1plus-checksum.o"}:
            raise ValueError(("unexpected object changes",len(changed)))
        result[name]=dict(stages=dict(zip(STAGES,map(sha,files),strict=True)),
            objects=len(obj),shared=len(common),changed=changed,
            options=sha256(raw).hexdigest(),normalized=sha256(normalized).hexdigest(),
            checksum_source=sha(folder/NATIVE/"cc1plus-checksum.cc"))
        print(name,*(key for key,h in result[name]["stages"].items()
                      if h==result["release"]["stages"][key]),"match",flush=True)
    return dict(format=1,results=result,scripts={k:sha(HERE/k) for k in SCRIPTS})


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for key in ("original","ordinary","fixed","output"):
        p.add_argument(key,type=Path)
    c=p.parse_args()
    data=compare(c.original,c.ordinary,c.fixed)
    with c.output.open("x") as file:
        json.dump(data,file,sort_keys=True,indent=2)
        print(file=file)
