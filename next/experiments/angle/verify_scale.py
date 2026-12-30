#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the rotated parallelism experiments against the same objects and arguments."""
from argparse import ArgumentParser
import gzip
import json

import scale
import six
from verify_angle import HERE, RESULTS, digest, validate, metrics, need, audit

BASE=HERE/"scale/results"
INVARIANT=("compiler","archive","lexical","profile","scripts","launcher","runtime","options",
           "original","sources","changes")
CASES=("j12-first","j12-balanced","j6-balanced","j12-check","j6-check")


def check(case,data,reference):
    jobs,mode=case[1:].split("-")
    jobs=int(jobs)
    need(data["scale"]==digest((HERE/"scale.py").read_bytes()) and
         data["builder"]==digest(scale.recipe(jobs)),"different benchmark code")
    if case=="j6-balanced":
        need(data["order_script"]==digest((HERE/"six.py").read_bytes()),"order generator")
        with six.two_passes():
            validate(data,mode,jobs)
    else:
        validate(data,mode,jobs)
    for k in INVARIANT:
        need(reference[k]==data[k],"changed "+k)
    # Compare concurrency at actual targets; compiler jobs may end in the same millisecond.
    for row in data["runs"]:
        intervals=row["steps"][0]["edges"]
        points=sorted((t,mark) for a,b in intervals.values() if a<b
                      for t,mark in ((a,1),(b,-1)))
        active=maximum=0
        for t,mark in points:
            active+=mark
            maximum=max(maximum,active)
        need(not active and maximum==jobs,("not saturated",jobs,maximum))


def verify():
    index=json.loads((BASE/"identity.json").read_text())
    need(set(index)==set(CASES)=={p.name[:-8] for p in BASE.glob("*.json.gz")},"scale study")
    ref=json.load(gzip.open(RESULTS/"first.json.gz"))
    validate(ref,"first")
    for case in CASES:
        raw=gzip.decompress((BASE/(case+".json.gz")).read_bytes())
        need(digest(raw)==index[case] and not audit.PRIVATE.search(raw),"report hash")
        data=json.loads(raw)
        check(case,data,ref)
        print(case,metrics(data))


if __name__=="__main__":
    ArgumentParser(description=__doc__).parse_args()
    verify()
