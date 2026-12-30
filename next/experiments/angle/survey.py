#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Count exact header matches on the pinned Qt Creator tree. No build commands run here."""
from argparse import ArgumentParser
from collections import defaultdict
import json
from pathlib import Path, PurePosixPath
import re
import sys

import angle_build as prepare
from angle_build import HERE, need, digest
sys.path.insert(0,str(HERE.parent/"nested"))
import opportunities as old

REPORT=HERE/"results/survey.json"
DIRECTORY="src/libs/qmlpuppetcommunication"
PATTERN=re.compile(old.BANNER+rb"#pragma once\n"+old.BANNER+rb"#include ("+prepare.ANGLE+rb")\n")


def collect(archive):
    totals,paths=old.commands()
    raw=old.read(archive,paths)
    before=old.find_groups(paths,lambda name:raw.get(name,b""))
    after=defaultdict(list)
    for i,(name,args) in enumerate(paths):
        path=PurePosixPath(name)
        if len(path.name)>255 or not old.BASE.fullmatch(path.name):
            continue
        first=old.OUTER.match(raw[name])
        if (not first or first[2]!=path.with_suffix(".h").name.encode()
                or first.end()>=min(len(raw[name]),8192)):
            continue
        body=raw.get(str(path.with_suffix(".h")),b"")
        h=PATTERN.match(body)
        if h and h.end()<min(len(body),8192):
            after[str(path.parent),args,first[1],h[0],h[1]].append(i)
    def counts(groups):
        sizes=sorted(len(g) for g in groups.values())
        return dict(matches=sum(sizes),groups=len(sizes),
                    eligible=sum(i for i in sizes if i>=3),pairs=sizes.count(2))
    entries=sorted((dict(indices=idx,header=k[4].decode(),directory=k[0],
                         options=digest(b"\0".join(s.encode() for s in k[1])),
                         outer=digest(k[2]),inner=digest(k[3]))
                    for k,idx in after.items() if len(idx)>=2),
                   key=lambda item:(-len(item["indices"]),item["indices"][0]))
    top=[paths[i][0] for i in entries[0]["indices"]]
    return dict(format=1,source=old.ARCHIVE_SHA,plan=old.PLAN_SHA,program=digest(Path(__file__).read_bytes()),
                totals=totals,quoted=counts(before),angle=counts(after),groups=entries,commands=top)


def verify(d):
    need(d["format"]==1 and d["source"]==old.ARCHIVE_SHA and d["plan"]==old.PLAN_SHA and
         d["program"]==digest(Path(__file__).read_bytes()),"experimental inputs")
    top=d["groups"][0]
    need(top["header"]=="<QMetaType>" and top["directory"]==DIRECTORY+"/commands"
         and all(str(PurePosixPath(s).parent)==top["directory"] for s in d["commands"])
         and len(set(d["commands"]))==len(top["indices"])==18,"selected family")
    used=set()
    for entry in d["groups"]:
        idx=entry["indices"]
        need(2<=len(idx)<=18 and idx==sorted(set(idx)) and not used.intersection(idx)
             and min(idx)>=0 and max(idx)<d["totals"]["cpp_source"]
             and re.fullmatch(prepare.ANGLE,entry["header"].encode()) is not None,
             "overlapping or invalid group")
        used.update(idx)
    counts=d["angle"]
    pairs=sum(len(r["indices"])==2 for r in d["groups"])
    need(len(used)==counts["eligible"]+2*pairs and counts["pairs"]==pairs
         and counts["groups"]==len(d["groups"])+counts["matches"]-len(used),"group counts")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path)
    p.add_argument("--record",action="store_true")
    a=p.parse_args()
    if a.archive:
        replay=collect(a.archive)
        verify(replay)
        if a.record:
            with REPORT.open("x") as f:
                json.dump(replay,f,sort_keys=True,indent=2)
                f.write("\n")
    else:
        need(not a.record,"source required")
    doc=json.loads(REPORT.read_bytes())
    verify(doc)
    if a.archive:
        need(doc==replay,"different survey")
    print(doc["totals"],doc["quoted"],doc["angle"])
