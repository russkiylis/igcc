#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""A helper-only comparison on an existing, externally frozen Mac Qt archive."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

import groups as g
from groups import canonical,need,packed
from precompute import signature
sys.path.insert(0,str(g.HERE.parent/"replay"))
from archive import Index,impact,h,m,read,digest


def records(root):
    raw,data,names,candidates = impact.reference()
    need(read(root/"report.json.gz")[0]==raw,"different archive")
    store = h.j.Slots(root/"slots")
    state = store.load()
    need(state["context"]==data["context"],"context drift")
    entries = {}
    for name in names:
        key = state["context"]["actions"][name]
        blob = m.slots.owned(m.slots.shard(store.before,key),64<<20)
        entry = json.loads(blob)
        need(canonical(entry)==blob and digest(blob)==state["lookup"][key] and
             entry["command"]==key and entry["format"]==1 and entry["old"] is True,
             "different command evidence")
        entries[name] = entry
    idx = Index(store,root/"qt6/QtCore/qtcore-config.h",entries,frozen=True)
    hits = idx.evaluate(frozen=True)
    need(candidates==sum(1<<i for i,s in enumerate(names) if s in hits),"different eligibility")
    for name,(pin,dep) in hits.items():
        row = data["rows"][name]["reference"]
        need(digest(store.get(pin))==row["output"] and digest(dep)==row["deps"],"wrong product")
    return idx,digest(raw),candidates


def run(root,original,batch,repeats):
    idx,parent,candidates = records(root)
    ordinary = packed(idx.header,idx.owners)
    plan = g.layout(idx.header,idx.owners,idx.uses_mtime,len(idx.payloads))
    before = signature(original,ordinary)
    baseline = g.run(batch,plan)
    # Compare every output to the old executable on its actual member paths,
    # before any timed calls. No group uses a precomputed expected digest.
    checked = 0
    for role,receipt in zip(plan.roles,plan.parse(baseline),strict=True):
        paths = [p for p,mask in idx.owners.items() if p!=bytes(idx.header) and
                 (mask,idx.uses_mtime.get(p,0))==role]
        packet = packed(idx.header,[*paths,bytes(idx.header)])
        need(signature(original,packet)==receipt.hex(),"different group signature")
        checked += len(paths)
    need(checked+1==len(idx.owners),"omitted paths")
    samples = []
    for i in range(repeats):
        row = [0,0]
        for side in ([0,1] if i%2==0 else [1,0]):
            start = now()
            if side:
                latest = g.run(batch,plan)
                need(plan.remaining(baseline,latest,candidates,frozen=True)==candidates,
                     "unexpected loss")
            else:
                need(signature(original,ordinary)==before,"unexpected change")
            row[side] = now()-start
            if side:
                need(latest==baseline,"group drift")
        samples.append(row)
    need(signature(original,ordinary)==before,"input drift")
    return dict(format=1,parent=parent,commands=len(idx.payloads),hits=candidates.bit_count(),
                paths=checked+1,owners=len(set(idx.owners.values())),groups=len(plan.roles),
                request=[len(ordinary),len(plan.request)],response=[65,len(baseline)],
                ns=samples,median_ns=[int(median(row[i] for row in samples)) for i in (0,1)],
                median_ratio=round(median(b/a for a,b in samples),5))


def validate(data):
    raw,_,names,candidates = impact.reference()
    stats = json.loads(read(g.HERE.parent/"impact.json")[0])
    impact.validate(stats)
    rows = data["ns"]
    need(set(data)=={"format","parent","commands","hits","paths","owners","groups","request",
                     "response","ns","median_ns","median_ratio"} and
         all(type(data[k]) is int for k in ("format","commands","hits","paths","owners","groups")) and
         data["format"]==1 and data["parent"]==digest(raw) and data["commands"]==len(names)
         and data["hits"]==candidates.bit_count() and data["paths"]==stats["paths"]
         and data["owners"]==stats["distinct_masks"] and
         data["owners"]-1<=data["groups"]<data["paths"] and
         data["response"]==[65,32*(2+data["groups"])] and
         all(type(v) is int for v in data["request"]) and len(data["request"])==2 and 0<data["request"][0]<data["request"][1]<=g.MAXIMUM
         and 2<=len(rows)<=40 and not len(rows)%2 and
         all(len(row)==2 and all(type(v) is int and 0<v<30_000_000_000 for v in row) for row in rows)
         and data["median_ns"]==[int(median(row[i] for row in rows)) for i in (0,1)]
         and data["median_ratio"]==round(median(b/a for a,b in rows),5),"bad study")
    return data["median_ns"]


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path,help="original private dates1 tree, read only")
    cli.add_argument("--pairs",type=int,default=10,choices=range(2,41,2))
    args = cli.parse_args()
    try:
        with TemporaryDirectory() as tmp:
            result = run(args.root.resolve(strict=True),*g.build(Path(tmp).resolve()),args.pairs)
            validate(result)
            print(json.dumps(result,sort_keys=True,indent=2))
    except Exception as exc:
        print("Refused",type(exc).__name__,file=sys.stderr)
        sys.exit(2)
