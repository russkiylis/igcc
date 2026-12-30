#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the Mac archives and optionally review a full three-file Qt run."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from bounds import inputs
from counter import names
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"exprstack"))
from compare import QT, DIAGNOSTICS, summary


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def hexhash(value):
    return isinstance(value,str) and re.fullmatch("[a-f0-9]{64}",value)


def archive(name, expected):
    data = (HERE/"results"/name).read_bytes()
    require(sha256(data).hexdigest()==expected, "archive changed "+name)
    return json.loads(data)


def check_mac():
    info = archive("mac-counts.json","556894b8c1a05eac201d5b3958ad9862e5c2b6a1b49aff9914e2e23d60f8c3d5")
    checks = archive("mac-bounds.json","5dc3373e93c67b72bac0e0035ffe596dd3fac02c0ce1af202c50f59f541d84cd")
    require(info["images"] == checks["images"] and len(set([*info["images"],info["measured"]]))==3,
            "distinct images")
    require(set(checks["cases"])=={n+level for n in inputs for level in ("-O0","-O2")},"bounds")
    require(set(info["cases"])==set(QT), "Qt inputs")
    total = Counter()
    for name,case in info["cases"].items():
        require(set(case["counts"])==set(names) and not case["tables"], name)
        total.update(case["counts"])
    require((total["unshare_leaf"], total["unshare"])==(303664,430837), "shortcut counts")
    require((total["contexts"],total["lookups"])==(716,0),"temporary tables")
    print("Mac",total["unshare_leaf"],"eligible roots of",total["unshare"],"and",len(checks["cases"]),"bounds")
    return info


def verify(data,ref,rounds,bounds=None):
    images = data["images"]
    require(set(images)=={"base","stack"} and all(map(hexhash,images.values())) and
            len(set(images.values()))==2,"distinct images")
    if bounds is not None:
        require(bounds["images"] == [images["base"],images["stack"]],"different bounds images")
        require(set(bounds["cases"])=={n+level for n in inputs for level in ("-O0","-O2")},"bounds cases")
        for result in bounds["cases"].values():
            require(len(result)==3 and all(map(hexhash,result)),"bounds digests")
    require(set(data["diagnostics"])==set(DIAGNOSTICS),"diagnostic cases")
    for name,(ok,text) in DIAGNOSTICS.items():
        item = data["diagnostics"][name]
        code,diag,asm,dep = item["products"]
        require(item["input"]==sha256((text+"\n").encode()).hexdigest(),name)
        require(type(code) is int and code==int(not ok) and hexhash(diag),name)
        require(all(hexhash(h) or (h is None and not ok) for h in [asm,dep]),name)
    require(set(data["cases"])==set(QT) and rounds in range(2,65,2),"Qt set or rounds")
    rows = []
    stats = {}
    for name,case in data["cases"].items():
        require(case["input"]==ref["cases"][name]["input"],"changed input "+name)
        code,*products = case["products"]
        require(type(code) is int and code==0 and len(products)==3 and all(map(hexhash,products)),name)
        require(len(case["rows"])==rounds,name)
        for i,row in enumerate(case["rows"]):
            require(list(row)==["base","stack"][::1 if i%2==0 else -1],"pair order")
            for v in row.values():
                require(isinstance(v,list) and len(v)==2 and all(type(n) is int and n>0 for n in v),"times")
        rows.extend(case["rows"])
        stats[name] = summary(case["rows"])
    stats["qt"] = summary(rows)
    return stats


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path,nargs="?")
    parser.add_argument("--bounds",type=Path)
    parser.add_argument("--rounds",type=int,default=12)
    args = parser.parse_args()
    ref = check_mac()
    if args.bounds and not args.report:
        parser.error("--bounds needs the timing report")
    if args.report:
        checks = json.loads(args.bounds.read_bytes()) if args.bounds else None
        for name,result in verify(json.loads(args.report.read_bytes()),ref,args.rounds,checks).items():
            print(name,result)
