#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit actual CMake builds for every spelling in the GNU 16.2 C++ option table."""
from collections import Counter
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import verify_compare as v
from verify_compare import lab, digest, need, audit
import standards_lab as fixture
from standards_lab import suite, edits

BASE=lab.HERE/"results"


def check(d):
    first=v.reference(False)
    need(d["format"]==1 and d["source"]==suite.SOURCE_SHA and d["inputs"]==fixture.inputs()
         and d["client"]==v.v.CLIENT and d["runtime"]==v.engines(first)["lab6"] and
         d["compilers"]=={k:first["compiler"][name] for k,name in
                           (("gnu","gnu"),("exp2","exp2"),("lab6","angle"))},"compiler or input")
    need(len(suite.DIALECTS)==28 and len(suite.CASES)==32,"option table")
    with TemporaryDirectory() as temp:
        need(d["fixture"]==fixture.setup(Path(temp)/"src"),"fixture changed")
    data=d["products"]
    need(set(d["runs"])==set(d["compilers"]) and v.v.sha(data["c"]) and
         set(data["cases"])==set(suite.CASES),"programs")
    thumb=edits.fingerprint(data)
    for key,r in d["runs"].items():
        need(r["digest"]==thumb and ("report" in r)==(key=="lab6"),"control outputs")
    live=d["runs"]["lab6"]
    session=live["report"]
    need(session["mode"]=="edit" and session["interactive"] and session["jobs"]==2 and
         session["version"]==lab.VERSION and session["check"] and session["overlap"] and
         session["angles"] and not (session["guards"] or session["trim"] or session["extra_parsers"])
         and 0<session["close_ns"]<=live["close_ns"],"session settings")
    expect=Counter()
    for name,(_,number,strict) in suite.CASES.items():
        item=data["cases"][name]
        need(item["result"]==f"{number} {int(strict)} 42 igcc" and v.v.sha(item["binary"])
             and set(item["objects"])==set(fixture.UNITS),"C++ program output")
        for obj in item["objects"].values():
            need(v.v.sha(obj["obj"]) and v.v.sha(obj["deps"]),"object or dependencies")
            if name!="long-option":
                expect[obj["obj"]]+=1
    step,=session["steps"]
    need(step["status"]==0 and step["launched"]==96 and step["groups"]==31
         and step["direct"]==3 and step["candidates"]==step["served"]==step["verified"]==93
         and step["results"]=={"shared":93} and step["reused"]>0,"dialect coverage")
    events=step["events"]
    need(len(events)==93 and all(e["mode"]=="nested" and e["result"]=="shared"
         and 0<e["check_ns"]<=e["ns"] for e in events) and
         Counter(e["object"] for e in events)==expect,"different checked products")
    print(len(suite.DIALECTS),"spellings,",len(suite.CASES),"linked controls,",
          step["verified"],"verified shared objects,",step["direct"],"passthrough")


if __name__=="__main__":
    raw=gzip.decompress((BASE/"standards.json.gz").read_bytes())
    need((BASE/"standards.sha256").read_text()==digest(raw)+"\n" and not audit.PRIVATE.search(raw),
         "report identity")
    check(json.loads(raw))
