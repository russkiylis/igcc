#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recompute paired statistics and verify the shape of a full exprstack run."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re

from compare import DIAGNOSTICS, QT, SYNTHETIC, synthetic, summary


def check(condition, label):
    if not condition:
        raise ValueError(label)


def digest(text):
    return sha256(text.encode()).hexdigest()


def hexdigest(value):
    return isinstance(value,str) and re.fullmatch("[a-f0-9]{64}",value) is not None


def verify(data, count=12, reference=None, *, qt_only=False):
    images = data["images"]
    check(set(images)=={"stack","base"} and all(map(hexdigest,images.values())) and
          len(set(images.values()))==2,"compiler identity")
    check(set(data["diagnostics"])==set(DIAGNOSTICS),"diagnostics")
    for name,(good,text) in DIAGNOSTICS.items():
        case = data["diagnostics"][name]
        code,diag,asm,dep = case["products"]
        check(case["input"]==digest(text+"\n") and type(code) is int and code==int(not good),name)
        check(hexdigest(diag) and (good or diag!=digest("")),name)
        check(all(hexdigest(p) or (not good and p is None) for p in (asm,dep)), name)
    names = list(QT) if qt_only else [*SYNTHETIC,*QT]
    check(list(data["cases"]) in (names,names[::-1]),"case order")
    check(type(count) is int and count in range(2,65,2),"pair count")
    stats, qt_rows = {}, []
    for name,case in data["cases"].items():
        if name in QT:
            check(hexdigest(case["input"]),name)
            qt_rows.extend(case["rows"])
        else:
            check(case["input"]==digest(synthetic(name)),name)
        if reference is not None:
            check(case["input"]==reference["cases"][name]["input"],"different input "+name)
        code,*products = case["products"]
        check(type(code) is int and code==0 and len(products)==3 and all(map(hexdigest,products)),name)
        check(len(case["rows"])==count,name)
        for i,row in enumerate(case["rows"]):
            check(list(row)==["base","stack"][::1 if i%2==0 else -1], "pair order")
            for t in row.values():
                check(isinstance(t,list) and len(t)==2 and all(type(n) is int and n>0 for n in t),"timing")
        stats[name] = summary(case["rows"])
    stats["qt"] = summary(qt_rows)
    return stats


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path)
    cli.add_argument("--reference", type=Path)
    cli.add_argument("--rounds", type=int, default=12)
    cli.add_argument("--qt-only", action="store_true", help="require exactly the three Qt cases")
    args = cli.parse_args()
    data = json.loads(args.report.read_bytes())
    ref = json.loads(args.reference.read_bytes()) if args.reference else None
    for name,metrics in verify(data,args.rounds,ref,qt_only=args.qt_only).items():
        print(name,metrics)
