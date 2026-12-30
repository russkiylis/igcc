#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only counterfactual: could fragments reproduce the full next snapshot?"""
from argparse import ArgumentParser
from dataclasses import dataclass
import json
from pathlib import Path

from boundary import FRAME,LIMIT,POISON,digest,frames,join,layout,require
from rebuild import one_body
from run_cache import versions
from snapshot import load
from verify_cache import original,verify

NAMES=("size","first","next","index","from","to","first_uid","next_uid",
       "entry_nothrow","exit_nothrow","align_needed","preferred")


@dataclass(frozen=True)
class Fragment:
    body: bytes
    dump: bytes


def records(data):
    """Call frames() first. Keep payloads as read-only views of one native stream."""
    stream=memoryview(data)
    pos=0
    while pos<len(stream):
        header=FRAME.unpack_from(stream,pos)
        pos+=FRAME.size
        yield header,stream[pos:pos+header[0]]
        pos+=header[0]


def extract(full,stats):
    """Take *only* changed function bodies and their dumps from the oracle."""
    require(full.index==frames(full.state,len(full.assembly)),"inconsistent recording index")
    wanted={item["index"] for item in stats["changes"]}
    result={}
    for header,payload in records(full.state):
        i,a,b=header[3:6]
        if i in wanted:
            result[i]=Fragment(one_body(full.assembly[a:b])[2],bytes(payload))
    require(set(result)==wanted,"missing fragments")
    return result


def replacement(item,shift):
    """One observed length change adjusts every subsequent absolute position."""
    a,b=item["start"],item["end"]
    before=shift
    shift+=item["size_new"]-item["size_old"]
    require(0<=a<b and a+before==item["trial_start"] and b+shift==item["trial_end"],
            "inconsistent change offsets")
    return shift


def project(old,stats,fresh):
    """Inputs deliberately exclude the complete target and its frame headers."""
    require(old.index==frames(old.state,len(old.assembly)),"inconsistent base index")
    changes=stats["changes"]
    edits={c["index"]:c for c in changes}
    require(0<len(changes)==len(edits)<=32 and set(fresh)==set(edits),"fragment set")
    segments=[]
    updated=bytearray()
    shift=cursor=derived=body=dump=0
    events=[]
    for header,payload in records(old.state):
        size=header[0]
        i,a,b=header[3:6]
        x=a+shift
        if i in edits:
            c=edits[i]
            fragment=fresh[i]
            require((c["start"],c["end"])==(a,b) and len(fragment.body)==c["size_new"]
                    and digest(fragment.body)==c["new"],"wrong replacement body")
            require(fragment.dump!=payload and 0<len(fragment.dump)<LIMIT,"missing fresh dump")
            _,left,_,right=one_body(old.assembly[a:b])
            segments.extend((memoryview(old.assembly)[cursor:a],left,fragment.body,right))
            cursor=b
            shift=replacement(c,shift)
            body+=len(fragment.body)
            dump+=len(fragment.dump)
            payload=fragment.dump
            events.append(f"{i} {a} {b} {x} {b+shift}")
        y=b+shift
        # Only size, from and to may differ. The other fields come from A.
        derived+=4*(size!=len(payload))+8*(a!=x)+8*(b!=y)
        require(len(updated)+FRAME.size+len(payload)<LIMIT,"oversized state")
        updated.extend(FRAME.pack(len(payload),*header[1:4],x,y,*header[6:]))
        updated.extend(payload)
    require(0<len(old.assembly)+shift<LIMIT,"oversized assembly")
    segments.append(memoryview(old.assembly)[cursor:])
    assembly=b"".join(segments)
    require(len(assembly)==len(old.assembly)+shift,"inconsistent assembly size")
    layout(old.index,frames(updated,len(assembly)),stats)
    # Reuse the original range checks, including every unchanged gap. A
    # reconstructed prefix is not evidence of what the real compiler emitted.
    first,a,b=(stats[k] for k in ("first_skipped","old_cut","new_cut"))
    events.extend((f"checkpoint {first} {a} {b}",f"done {len(old.index)} {len(edits)}"))
    stream=("\n".join(events)+"\n").encode()
    joined,details=join(old.assembly,assembly[:b]+POISON,old.index,stream,stats["through"])
    require(joined==assembly and all(stats[k]==v for k,v in details.items()),"transition evidence")
    # Count whole fields by provenance, not individual bytes that happen to match.
    counts=dict(assembly=dict(reused=len(assembly)-body,fresh_body=body),
                state=dict(reused=len(updated)-derived-dump,fresh_dump=dump,
                           derived_fields=derived),events=dict(reused=len(old.events)))
    return assembly,bytes(updated),old.events,counts


def compare(old,full,stats,fresh=None):
    fragments=extract(full,stats) if fresh is None else fresh
    assembly,state,events,counts=project(old,stats,fragments)
    require(assembly==full.assembly,"assembly differs outside the modeled changes")
    require(events==full.events,"span map or final event differs")
    if state!=full.state:
        for (a,p),(b,q) in zip(records(state),records(full.state),strict=True):
            for key,x,y in zip(NAMES,a,b,strict=True):
                require(x==y,f"frame {a[3]}: {key} differs ({x} vs {y})")
            require(p==q,f"frame {a[3]}: GIMPLE payload differs")
        raise ValueError("state encoding differs")
    return counts


def inspect(cache,inputs,docs):
    # Check the existing independent controls and reconstruct both joins first.
    rows=verify(cache,inputs,docs)
    prior=None
    counts={}
    for k in "ABC":
        r=rows[k]
        snap=load(cache,k,r["context"],inputs[k],prior.seal if prior else None)
        require(snap.seal==r["seal"],"snapshot changed between checks")
        if prior:
            counts[k]=compare(prior,snap,r["replay"])
        prior=snap
    return counts


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("cache",type=Path)
    cli.add_argument("reports",nargs="+",type=Path,help="same report arguments as verify_cache.py")
    args=cli.parse_args()
    try:
        data=inspect(args.cache,versions(original(args.archive)),
                     [json.loads(p.read_bytes()) for p in args.reports])
    except (ValueError,OSError,KeyError,TypeError) as exc:
        cli.exit(2,f"asmcache model refused: {exc}\n")
    print(json.dumps(dict(model="full-record fragments only",bytes=data),sort_keys=True))
