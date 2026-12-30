#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check every shared result, successful or not, plus every deliberate refusal."""
from collections import Counter
import gzip
import json
from verify_angle import RESULTS, sha, audit, validate
from angle_build import HERE, digest, need
import sys
sys.path.insert(0, str(HERE))
import angle_cases as c

BASE=HERE/"stress/results"
EMPTY=digest(b"")


def check(d,first):
    need(d["format"]==1 and d["inputs"]==c.g.scripts(c.__file__) and
         d["runtime"]==first["runtime"] and d["compiler"]==first["compiler"]["angle"]
         and d["reference"]==first["compiler"]["exp2"] and 1<=d["workers"]<=12,
         "wrong tool or source")
    counts=Counter()
    for case,(flags,form,key) in zip(d["cases"],c.plan(),strict=True):
        need((case["flags"],case["form"],case["special"])==(list(flags),list(form),key),
             "input order")
        for row,(name,status) in zip(case["results"],c.requests(key),strict=True):
            v=row["trial"]
            need(row["name"]==name and set(v)=={"status","obj","deps","stderr"} and
                 v["status"]==status and sha(v["stderr"]),"case result")
            counts[status]+=1
            if status==125:
                need(set(row)=={"name","trial"} and v["obj"] is v["deps"] is None and
                     v["stderr"]!=EMPTY,"invalid refusal")
            else:
                need(v==row["ordinary"]==row["reference"],"mismatched product")
                need((v["stderr"]!=EMPTY)==(name in ("warn","broken")),"diagnostic")
                if status==0:
                    need(sha(v["obj"]) and sha(v["deps"]) and EMPTY not in (v["obj"],v["deps"]),
                         "empty object or dependency output")
                else:
                    need(name=="broken" and v["obj"] is None,"failed compilation")
    return counts


def verify():
    first=json.load(gzip.open(RESULTS/"first.json.gz"))
    validate(first,"first")
    raw=gzip.decompress((BASE/"cases.json.gz").read_bytes())
    need(not audit.PRIVATE.search(raw) and (BASE/"cases.sha256").read_text()==digest(raw)+"\n",
         "unrecognized or private report")
    print("Siblings",dict(check(json.loads(raw),first)))


if __name__=="__main__":
    verify()
