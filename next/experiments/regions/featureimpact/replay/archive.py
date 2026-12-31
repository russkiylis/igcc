#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recheck the original cross-assembly archive without changing a single input."""
from argparse import ArgumentParser
from collections import Counter
from itertools import combinations
import json
import os
from pathlib import Path
import sys

from selective import REGIONS,Index,h,read,m,digest,canonical,need
sys.path.insert(0,str(REGIONS/"featureimpact"))
import impact


def replay(root):
    raw,data,names,candidates = impact.reference()
    need(read(root/"report.json.gz")[0]==raw,"unexpected archive")
    store = h.j.Slots(root/"slots")
    state = store.load()
    need(state["context"]==data["context"] and set(state["lookup"])==
         set(state["context"]["actions"].values()),"generation change")
    header = root/"qt6/QtCore/qtcore-config.h"
    current = read(header)[0]
    need(digest(current)==m.AFTER,"different recorded edit")
    entries,expected,primary,dependencies = {},{},{},{}
    for name in names:
        slot = state["context"]["actions"][name]
        encoded = m.slots.owned(m.slots.shard(store.before,slot),64<<20)
        entry = json.loads(encoded)
        need(digest(encoded)==state["lookup"][slot] and canonical(entry)==encoded and
             entry["command"]==slot and entry["format"]==1 and entry["old"] is True,"unbound slot")
        parts = {role:store.get(pin) for role,pin in entry["parts"].items()}
        row = data["rows"][name]
        dep,old = parts["dep"],parts["selected"]
        need(digest(old)==m.slots.BEFORE and digest(dep)==row["initial"]["deps"] and
             digest(parts["product"])==row["initial"]["output"],"different collected input")
        kind,key = h.classify(old,current)
        need(kind=="feature","unsupported historical edit")
        decision = h.evidence(old,key,tuple(entry["origin"]),parts)
        need((decision or "candidate")==row["decision"],"different eligibility")
        if not decision:
            pin = digest(parts["product"])
            need(row["reference"]==dict(output=pin,deps=digest(dep),diagnostics=digest(b""),status=0),
                 "different control")
            expected[name] = pin,dep
        primary[name] = bytes(m.dependencies(dep)[0])
        need(primary[name].rsplit(b"/",1)[-1]==name.encode(),"source mismatch")
        dependencies[name] = {query[1:] for query in m.direct.queries(parts["search"])}
        dependencies[name].update(bytes(path) for path in m.dependencies(dep))
        entries[name] = entry
    idx = Index(store,header,entries,frozen=True)
    need(idx.evaluate(frozen=True)==expected,"different candidate or payload")
    need(idx.owners==impact.affected(dependencies,names),"path mismatch")
    # Project exact simultaneous changes to pairs of distinct primary files.
    # Check masks against an independent scan of each individual request.
    physical = [(s.st_dev,s.st_ino) for path in primary.values() for s in [os.stat(path)]]
    need(len(set(physical))==len(primary),"source alias")
    pairs = Counter()
    for a,b in combinations(primary.values(),2):
        mask = candidates & ~(idx.owners[a]|idx.owners[b])
        slow = sum(1<<i for i,name in enumerate(names) if name in expected
                   and a not in dependencies[name] and b not in dependencies[name])
        need(mask==slow,"different pair decision")
        pairs[str(mask.bit_count())] += 1
    return dict(parent=digest(raw),commands=len(names),hits=len(expected),
                masks=len(set(idx.owners.values())),names=len(idx.owners),pairs=dict(pairs))


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(replay(args.root.resolve(strict=True)),sort_keys=True,indent=2))
    except Exception as exc:
        print("Replay refused",type(exc).__name__,file=sys.stderr)
        sys.exit(2)
