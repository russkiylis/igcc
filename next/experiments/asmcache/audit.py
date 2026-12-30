#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the three separate reports without reopening the cache or compiling."""
from argparse import ArgumentParser
from functools import cache
import gzip
import json
from pathlib import Path

from boundary import ENV,FRAME,HERE,LIMIT,digest,prefixes,require,source
from run_cache import scripts
from snapshot import canonical,sha

CHAIN=HERE/"results/chain.json"
REFERENCE="f189f72f7cbc51956696ae068ce94071234bd6f5516116fdd985d7f27f6ca636"
SCRIPT_SET="899ad04b43ec56481102f37d4fb00c1a10d39a5ea6f7448abf7f5da2dc84f90d"
CLOCK={"compile_ns","prepare_ns","assemble_ns","ns"}
CUT={"first_skipped","through","omitted","old_cut","new_cut","checked_gap","changes"}
INTERVALS=("scan_ns","replay_ns","validation_ns","refresh_ns")
COMMON={"source","headers","context","parent","seal","control","control_asm",
        "direct_ns","total_ns","bytes","record","recorded_asm","recording","replay",*INTERVALS}
TRIAL={"candidate","joined_asm"}


@cache
def reference():
    # Same three source versions. The previous experiment reached C from A.
    raw=gzip.decompress((HERE.parent/"checkpoint/results/full.json.gz").read_bytes())
    require(digest(raw)==REFERENCE,"checkpoint reference changed")
    return json.loads(raw)


def fields(value,names):
    require(type(value) is dict and set(value)==set(names),"unexpected object fields")


def number(v,minimum=1):
    return type(v) is int and minimum<=v<1<<63


def profile(p):
    ref=reference()
    fields(p,{"compiler","driver","assembler","flags","environment","archive",
              "plan","options","plugin","generated","scripts"})
    require(p["archive"]==prefixes.ARCHIVE_SHA==ref["archive"] and p["plan"]==prefixes.PLAN_SHA
            and p["options"]==ref["options"] and p["compiler"]==ref["compiler"]
            and p["environment"]==digest(canonical(ENV)) and p["generated"]==digest(source())
            and p["scripts"]==scripts() and digest(canonical(p["scripts"]))==SCRIPT_SET,
            "input, compiler or runner identity")
    names=("driver","assembler","flags","plugin")
    require(all(sha(p[k]) for k in names) and len({p[k] for k in names})==len(names),
            "tool or command digest")


def timing(r):
    trial=r["replay"] is not None
    for key,interval in (("record","refresh_ns"),("replay","replay_ns")):
        if key=="replay" and not trial:
            continue
        stats=r[key]
        fields(stats,CLOCK if key=="record" else CLOCK|CUT)
        require(all(number(stats[k]) for k in CLOCK) and number(r[interval])
                and sum(stats[k] for k in CLOCK-{"ns"})==stats["ns"]<=r[interval],
                "compiler timing")
    require(all(number(r[k],0 if k=="replay_ns" else 1) for k in INTERVALS)
            and number(r["total_ns"]) and sum(r[k] for k in INTERVALS)==r["total_ns"]
            and number(r["direct_ns"]) and r["direct_ns"]<r["validation_ns"],
            "phase timing")


def transition(slot,stats):
    ref=reference()
    record=ref["base"]["record"]
    n=record["functions"]
    line=403 if slot=="B" else 512
    hits=[i for i,a,b in record["spans"] if a<=line<=b]
    through=max(hits)
    require(all(number(stats[k]) for k in CUT-{"changes"})
            and stats["through"]==through and stats["first_skipped"]==through+1
            and stats["omitted"]==n-through,"wrong skip boundary")
    changes=stats["changes"]
    require(type(changes) is list and len(changes)==1,"one replacement expected")
    c=changes[0]
    expected=ref["after"]["loop" if slot=="B" else "value"]["mapped"]["changes"][0]
    fields(c,expected)
    hashes={"old","new","symbol"}
    require(all(number(c[k]) for k in set(c)-hashes) and c["index"] in hits
            and all(c[k]==expected[k] for k in hashes|{"size_old","size_new","index"}),
            "unrecognized function or body")
    # Old path spellings affect absolute positions and whole-file hashes.
    # Compare the frame extent and both actual ranges within this run.
    a,b,x,y=(c[k] for k in ("start","end","trial_start","trial_end"))
    old,new,gap=(stats[k] for k in ("old_cut","new_cut","checked_gap"))
    require(a==x and b-a-c["size_old"]==y-x-c["size_new"]>=0
            and old-b==new-y==gap>=through-c["index"]
            and new-old==c["size_new"]-c["size_old"]
            and max(old,new)+stats["omitted"]<LIMIT,"range, shift or unchecked gap")
    return c


def verify(docs):
    require(type(docs) is list and len(docs)==3,"need reports A, B and C")
    ref=reference()
    samples=(ref["base"],ref["after"]["loop"],ref["rounds"][0])
    rows={}
    seals,objects,assemblies=set(),set(),set()
    parent=None
    for slot,doc,sample in zip("ABC",docs,samples,strict=True):
        fields(doc,{"format","step","profile","rows"})
        fields(doc["rows"],{slot})
        require(type(doc["format"]) is int and doc["format"]==1 and doc["step"]==slot,
                "expected three ordered, separate processes")
        r=doc["rows"][slot]
        fields(r,COMMON if slot=="A" else COMMON|TRIAL)
        rows[slot]=r
        if slot=="A":
            p=doc["profile"]
            profile(p)
            headers=r["headers"]
            require(sha(headers),"headers")
            context=digest(canonical(dict(profile=p,headers=headers)))
        require(doc["profile"]==p and r["headers"]==headers and r["context"]==context
                and r["source"]==sample["source"] and r["parent"]==parent
                and sha(r["seal"]) and r["seal"] not in seals,"stale or broken chain")
        parent=r["seal"]
        seals.add(parent)
        out=r["control"]
        fields(out,{"obj","deps","status","stderr"})
        require(type(out["status"]) is int and out["status"]==0 and out["stderr"]==digest(b"")
                and sha(out["obj"]) and sha(out["deps"]) and sha(r["control_asm"])
                and out["deps"]==rows["A"]["control"]["deps"]
                and len({out["obj"],out["deps"],out["stderr"],r["control_asm"]})==4
                and canonical(r["recording"])==canonical(out)
                and r["recorded_asm"]==r["control_asm"],"recording differs from ordinary GCC")
        objects.add(out["obj"])
        assemblies.add(r["control_asm"])
        if slot=="A":
            require(r["replay"] is None,"replay on baseline")
        else:
            require(type(r["replay"]) is dict and canonical(r["candidate"])==canonical(out)
                    and r["joined_asm"]==r["control_asm"],"unverified replay")
        timing(r)
        n=ref["base"]["record"]["functions"]
        require(number(r["bytes"]) and (FRAME.size+2)*n<r["bytes"]<2*LIMIT+(16<<20),
                "impossible snapshot size")
    require(len(assemblies)==len(objects)==3,"unchanged control result")
    b,c=rows["B"]["replay"],rows["C"]["replay"]
    loop,value=transition("B",b),transition("C",c)
    require(b["new_cut"]==c["old_cut"] and b["first_skipped"]==c["first_skipped"]
            and loop["trial_end"]<=value["start"] and loop["index"]<value["index"]
            and b["checked_gap"]-c["checked_gap"]==value["end"]-loop["trial_end"],
            "B assembly does not connect the two cuts")
    for slot,cut in zip("ABC",(b["old_cut"],b["new_cut"],c["new_cut"]),strict=True):
        require(rows[slot]["bytes"]>cut+b["omitted"]+(FRAME.size+1)*n,
                "snapshot too short for reported boundary")
    return rows


def unique(pairs):
    require(len(dict(pairs))==len(pairs),"duplicate JSON key")
    return dict(pairs)


def read(raw,pin=None):
    require(0<len(raw)<=1<<20,"unexpected report size")
    require(pin is None or digest(raw)==pin,"report digest")
    return verify(json.loads(raw.decode("utf8"),object_pairs_hook=unique))


def saved_pin(path):
    text=path.read_text(encoding="ascii").strip()
    require(sha(text),"expected a single lowercase SHA-256 in chain.sha256")
    return text


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("report",nargs="?",type=Path,help="unpublished JSON array (default checks the pinned record)")
    cli.add_argument("--expect",help="independently retained SHA-256 of the exact JSON bytes")
    args=cli.parse_args()
    try:
        pin=args.expect
        if args.report is None:
            saved=saved_pin(CHAIN.with_suffix(".sha256"))
            require(pin is None or pin==saved,"conflicting digests")
            pin=saved
        with (args.report or CHAIN).open("rb") as f:
            content=f.read((1<<20)+1)
        rows=read(content,pin)
    except (OSError,ValueError,RecursionError,OverflowError) as exc:
        cli.exit(2,f"asmcache audit refused: {exc}\n")
    print("Verified SHA-256" if pin else "Unpinned SHA-256",digest(content))
    for slot,r in rows.items():
        detail=r["replay"]
        print(slot,r["bytes"],"bytes",detail["omitted"] if detail else 0,"omitted",
              detail["checked_gap"] if detail else 0,"gap bytes",
              "%.3fs total"%(r["total_ns"]/1e9))
    print("Report checks only. Reconstructing the assembly requires the snapshots.")
