#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate compact storage accounting against the independently checked A/B/C reports."""
from argparse import ArgumentParser
from itertools import product
import json
from pathlib import Path

import pack as p
import audit as chain
from boundary import FRAME,LIMIT,digest,require
from snapshot import canonical,sha

HERE=Path(__file__).resolve().parent
RESULTS=HERE/"results"
PACK="95b605ef97e91aaff8ff06c5c478de05dfd214cfc736cdd1d21e4313fe76b64f"
SHARED={"original_bytes","compact_files","compact_allocated","restore_and_check_ns",
        "compared_files","seal","compact_seal"}
WRITTEN={"compact_payload_z","fragments","source_files","source_allocated","source_load_ns",
         "independent_payload_z","independent_compress_ns","encode_and_sync_ns"}
DELTA={"header_exceptions","payload_exceptions"}
TOTAL={"original_bytes","compact_files","compact_allocated","compared_files"}
PACK_TOTAL={"source_allocated","independent_payload_z","compact_payload_z"}
DUMMY="0"*64


def files_metadata(k,row,sizes):
    # Exact canonical length. The part digests are absent but always 64 ASCII digits.
    parts={name:[n,DUMMY] for name,n in zip(p.s.PARTS,sizes,strict=True)}
    return dict(format=1,slot=k,context=row["context"],source=row["source"],parent=row["parent"],
                receipt=dict(**row["control"],asm=row["control_asm"]),parts=parts)


def plausible_lengths(total,digits):
    # The pack report exposes only the sum of three zlib sizes. Check whether
    # some triple of allowed lengths could occupy precisely this many digits.
    options=[]
    for maximum in p.BOUNDS.values():
        limit=maximum+(1<<20)-1
        options.append([(i,10**(i-1),min(10**i-1,limit)) for i in range(1,len(str(limit))+1)])
    return any(sum(d for d,_,_ in combo)==digits and
               sum(a for _,a,_ in combo)<=total<=sum(b for _,_,b in combo)
               for combo in product(*options))


def details(k,x,row,assembly,n):
    fr=x["fragments"]
    chain.fields(fr,p.BOUNDS)
    require(all(chain.number(fr[name]) and fr[name]<cap for name,cap in p.BOUNDS.items()),
            "raw fragment sizes")
    stats=row["replay"]
    if k=="A":
        require(x["independent_payload_z"]==x["compact_payload_z"] and
                sum(fr.values())==row["bytes"],"incorrect baseline")
        assembly=fr["assembly.z"]
    else:
        assembly+=stats["new_cut"]-stats["old_cut"]
        require(fr["assembly.z"]==sum(c["trial_end"]-c["trial_start"] for c in stats["changes"]),
                "wrong assembly fragment size")
    state=row["bytes"]-assembly-fr["events.z"]
    require(0<assembly<LIMIT and (FRAME.size+1)*n<=state<LIMIT,"impossible native sizes")
    if k!="A":
        h,d=x["header_exceptions"],x["payload_exceptions"]
        size=fr["state.z"]-len(p.MAGIC)
        least=FRAME.size*h+p.ENTRY.size*max(h,d)+d
        most=FRAME.size*h+p.ENTRY.size*min(n,h+d)+(state-FRAME.size*n-(n-d) if d else 0)
        require(max(h,d)<=n and least<=size<=most,"state exception accounting")
    full=files_metadata(k,row,(state,assembly,fr["events.z"]))
    require(x["source_files"]==x["original_bytes"]==row["bytes"]+len(canonical(full))+65,
            "original file lengths")
    # Three sizes in the compressed signatures below each take one digit here.
    entries={name:[[length,DUMMY],[0,DUMMY]] for name,length in fr.items()}
    meta=dict(format=1,slot=k,previous=None if k=="A" else DUMMY,origin=full,
              entries=entries,transition=stats)
    digits=x["compact_files"]-x["compact_payload_z"]-65-len(canonical(meta))+3
    require(plausible_lengths(x["compact_payload_z"],digits),"compact file lengths")
    return assembly


def check(doc,rows,packed=None):
    chain.fields(doc,{"format","codec","rows","total"})
    chain.fields(doc["rows"],"ABC")
    require(type(doc["format"]) is int and doc["format"]==1 and doc["codec"]=="zlib-1",
            "unexpected codec or format")
    writing=packed is None
    n=rows["B"]["replay"]["through"]+rows["B"]["replay"]["omitted"]
    assembly=None
    stamps=set()
    for k in "ABC":
        x=doc["rows"][k]
        names=SHARED if not writing else SHARED|WRITTEN|(set() if k=="A" else DELTA)
        chain.fields(x,names)
        for field in names-{"fragments","seal","compact_seal"}:
            minimum=0 if field in DELTA|{"compared_files","source_allocated","compact_allocated"} else 1
            require(chain.number(x[field],minimum),"invalid count or duration")
            if field.endswith("_allocated"):
                require(x[field]%512==0,"invalid allocated block count")
        require(x["seal"]==rows[k]["seal"] and sha(x["compact_seal"])
                and x["compact_seal"]!=x["seal"] and x["compact_seal"] not in stamps
                and x["compared_files"]==(5 if writing else 0),"generation identity or comparison count")
        stamps.add(x["compact_seal"])
        if writing:
            assembly=details(k,x,rows[k],assembly,n)
        else:
            first=packed["rows"][k]
            require(all(x[f]==first[f] for f in ("seal","compact_seal","compact_files","original_bytes")),
                    "second process opened different data")
    totals=TOTAL|PACK_TOTAL if writing else TOTAL
    chain.fields(doc["total"],totals)
    for field in totals:
        require(chain.number(doc["total"][field],0) and
                doc["total"][field]==sum(x[field] for x in doc["rows"].values()),"wrong totals")
    return doc["total"]


def content(path,pin=None):
    with path.open("rb") as f:
        raw=f.read((1<<20)+1)
    require(0<len(raw)<=1<<20 and (pin is None or digest(raw)==pin),"size or digest mismatch")
    return raw


def verify(pack,rows,reopen=None):
    require(digest((HERE/"pack.py").read_bytes())==PACK,"changed packer")
    first=json.loads(pack.decode("utf8"),object_pairs_hook=chain.unique)
    total=check(first,rows)
    if reopen is not None:
        check(json.loads(reopen.decode("utf8"),object_pairs_hook=chain.unique),rows,first)
    return total


def audit(pack=None,reopen=None,chain_path=None,expect=None,expect_reopen=None,expect_chain=None):
    def read(path,default,expected):
        if path is None:
            path=default
            pin=chain.saved_pin(default.with_suffix(".sha256"))
            require(expected is None or expected==pin,"conflicting pins")
            expected=pin
        return content(path,expected)
    rows=chain.read(read(chain_path,chain.CHAIN,expect_chain))
    first=read(pack,RESULTS/"pack.json",expect)
    second=None
    if pack is None or reopen is not None:
        second=read(reopen,RESULTS/"reopen.json",expect_reopen)
    else:
        require(expect_reopen is None,"missing reopen report")
    return verify(first,rows,second)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("pack",type=Path,nargs="?")
    cli.add_argument("reopen",type=Path,nargs="?")
    cli.add_argument("--chain",dest="chain_path",type=Path,help="three JSON reports in one array")
    for name in ("expect","expect-reopen","expect-chain"):
        cli.add_argument("--"+name,help="expected SHA-256 for explicit input")
    args=cli.parse_args()
    try:
        t=audit(**vars(args))
    except (OSError,ValueError,TypeError,IndexError,KeyError,RecursionError,OverflowError) as exc:
        cli.exit(2,f"compact audit refused: {exc}\n")
    print("Source files",t["original_bytes"],"bytes. Compact files",t["compact_files"],"bytes.")
    print("Compressed payloads alone",t["independent_payload_z"],"independent,",
          t["compact_payload_z"],"with deltas.")
    print(t["compared_files"],"file comparisons recorded.",
          "Second read checked." if args.pack is None or args.reopen else "No separate read supplied.")
