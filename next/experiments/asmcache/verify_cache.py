#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline validation of all three sealed generations, including every boundary."""
from argparse import ArgumentParser
import json
from pathlib import Path
import tarfile

from boundary import POISON,digest,join,layout,predict,prefixes,require,source
from snapshot import canonical,load,read,sha
from run_cache import INPUT,scripts,sha_file,versions


def original(archive):
    require(sha_file(archive)==prefixes.ARCHIVE_SHA,"wrong Qt archive")
    with tarfile.open(archive,"r|gz") as src:
        for item in src:
            if item.isfile() and item.name==prefixes.TREE+INPUT and 0<item.size<1<<20:
                return src.extractfile(item).read()
    raise ValueError("settings.cpp missing")


def clocks(stats):
    values=[stats[k] for k in ("compile_ns","prepare_ns","assemble_ns")]
    require(all(type(v) is int and v>0 for v in values) and sum(values)==stats["ns"],
            "incomplete timing")


def replay(old,new,before,after,stats):
    layout(old.index,new.index,stats)
    through,mapped=predict(old.spans,before,after)
    first=stats["first_skipped"]
    require(first==through+1<=len(new.index)==len(old.index),"stale skip boundary")
    cut=new.index[through][0]
    rows=[]
    for item in stats["changes"]:
        i=item["index"]
        require(0<i<=through and any(i in group for group in mapped.values()),"unexpected change")
        rows.append(" ".join(map(str,(i,*old.index[i-1],*new.index[i-1]))))
    require(all(any(c["index"] in hits for c in stats["changes"]) for hits in mapped.values()),
            "missing mapped edit")
    rows.extend((f"checkpoint {first} {old.index[through][0]} {cut}",
                 f"done {len(old.index)} {len(rows)}"))
    events=("\n".join(rows)+"\n").encode()
    assembly,details=join(old.assembly,new.assembly[:cut]+POISON,old.index,events,through)
    require(assembly==new.assembly and all(stats[k]==v for k,v in details.items()),
            "unverified suffix or transition")
    clocks(stats)


def verify(cache,inputs,docs):
    profile=docs[0]["profile"]
    require(profile["archive"]==prefixes.ARCHIVE_SHA and profile["plan"]==prefixes.PLAN_SHA
            and profile["scripts"]==scripts() and profile["generated"]==digest(source())
            and profile["compiler"]["target"]=="x86_64-linux-gnu"
            and sha(profile["compiler"]["cc1plus"])
            and all(sha(profile[k]) for k in ("driver","assembler","flags","environment","plugin")),
            "toolchain or script identity")
    rows={}
    for d in docs:
        require(d["format"]==1 and d["profile"]==profile and d["step"] in ("A","B","C","all"),
                "report identity")
        slots="ABC" if d["step"]=="all" else d["step"]
        require(set(d["rows"])==set(slots) and not set(rows)&set(slots),"duplicate or incomplete step")
        rows.update(d["rows"])
    require(set(rows)==set("ABC"),"incomplete chain")
    headers=rows["A"]["headers"]
    require(sha(headers),"header fingerprint")
    context=digest(canonical(dict(profile=profile,headers=headers)))
    prior=prev=None
    objects=set()
    for slot in "ABC":
        r=rows[slot]
        parent=prior.seal if prior else None
        snap=load(cache,slot,context,inputs[slot],parent)
        manifest=json.loads(read(cache/slot/"manifest.json",65536))
        require(r["parent"]==parent and r["seal"]==snap.seal and r["headers"]==headers
                and r["context"]==context and r["source"]==digest(inputs[slot])
                and r["bytes"]==len(snap.assembly)+len(snap.state)+len(snap.events),
                "slot identity")
        require(r["control"]==r["recording"] and r["recorded_asm"]==r["control_asm"]
                and manifest["receipt"]==dict(**r["control"],asm=r["control_asm"]),"controls")
        objects.add(r["control"]["obj"])
        clocks(r["record"])
        intervals=[r[k] for k in ("scan_ns","replay_ns","validation_ns","refresh_ns")]
        require(all(type(t) is int and t>=0 for t in intervals)
                and sum(intervals)==r["total_ns"] and r["scan_ns"]>0
                and 0<r["direct_ns"]<=r["validation_ns"] and r["record"]["ns"]<=r["refresh_ns"],
                "elapsed times")
        if prior:
            require(r["candidate"]==r["control"] and r["joined_asm"]==r["control_asm"]
                    and r["replay"]["ns"]<=r["replay_ns"],"unverified candidate")
            replay(prior,snap,prev,inputs[slot],r["replay"])
        else:
            require(r["replay"] is None and "candidate" not in r,"base replay")
        prior,prev=snap,inputs[slot]
    require(len(objects)==3,"a source change did not change its object")
    return rows


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("cache",type=Path)
    cli.add_argument("reports",nargs="+",type=Path)
    args=cli.parse_args()
    rows=verify(args.cache,versions(original(args.archive)),
                [json.loads(p.read_bytes()) for p in args.reports])
    for key,r in rows.items():
        print(key,r["bytes"],"cached bytes,",r["replay"]["omitted"] if r["replay"] else 0,
              "omitted functions, %.3fs including verification and refresh"%(r["total_ns"]/1e9))
