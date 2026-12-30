#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Explain exact .s differences after a verified edit. Never used to authorize hits."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
import re
from hashlib import sha256

LABEL = re.compile(rb"(?<![\w.$])\.L(F[BE]|LSDA)([0-9]+)(?![\w.$])")


def fingerprint(data):
    return sha256(data).hexdigest()


def normalize(data):
    mapping = {}
    def replace(m):
        index = mapping.setdefault(int(m[2]), len(mapping))
        return b".L"+m[1]+str(index).encode()
    return LABEL.sub(replace,data), list(mapping)


def compare(a,b):
    before, indices = normalize(a)
    after, new = normalize(b)
    if before != after:
        return dict(labels_only=False)
    if len(indices) != len(new):
        raise ValueError("not a bijection")
    changes = Counter(y-x for x,y in zip(indices,new) if x != y)
    return dict(labels_only=True, different_lines=sum(x!=y for x,y in
                zip(a.splitlines(),b.splitlines(),strict=True)),
                groups=len(indices), shifts={str(k):v for k,v in changes.items()})


def run(root,out):
    report=(root/"report.json.gz").read_bytes()
    data=json.loads(gzip.decompress(report))
    if data["kind"] != "assembly":
        raise ValueError("assembly only")
    rows = {}
    for name,r in data["rows"].items():
        old,new = r["initial"]["output"],r["final"]["output"]
        if old and new and old!=new:
            a,b = ((root/k/r["action"]/"product").read_bytes() for k in ("previous","next"))
            if (fingerprint(a), fingerprint(b)) != (old,new):
                raise ValueError("saved products differ")
            rows[name]=compare(a,b)
    result=dict(format=1, report=fingerprint(report),script=fingerprint(Path(__file__).read_bytes()),rows=rows)
    with out.open("x") as f:
        json.dump(result,f,sort_keys=True,indent=2)
        f.write("\n")
    print(rows)


if __name__ == "__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    run(args.work,args.out)
