#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Separate executable bytes from BOLT command-line notes in the repeated builds."""
from argparse import ArgumentParser
from pathlib import Path
from struct import Struct

from time_host import HERE,digest,require,save

HEADER=Struct("<16sHHIQQQIHHHHHH")
ENTRY=Struct("<IIQQQQIIQQ")
NOTE=b".note.bolt_info"
PATHS={"generic":"plain1/current","wide":"isatrain1/bolt",
       "generic_repeat":"repetition1/generic/bolt","wide_repeat":"repetition1/wide/bolt",
       "matched":"isa2/bolt","alternate":"isa2/alt"}


def sections(raw):
    h=HEADER.unpack_from(raw)
    require(h[0][:6]==b"\x7fELF\x02\x01" and h[2]==62 and h[11]==ENTRY.size and h[13]<h[12],
            "expected little-endian amd64 ELF64")
    entries=[ENTRY.unpack_from(raw,h[6]+i*ENTRY.size) for i in range(h[12])]
    s=entries[h[13]]
    names=raw[s[4]:s[4]+s[5]]
    executable={}
    note=None
    for start,kind,flags,va,offset,size,*_ in entries:
        if not size or kind==8:
            continue
        require(start<len(names) and offset+size<=len(raw),"section range")
        name=names[start:names.index(b"\0",start)]
        if flags&4:
            key=name.decode("ascii")
            require(key and key not in executable,"duplicate code")
            executable[key]=dict(address=va,size=size,digest=digest(raw[offset:offset+size]))
        if name==NOTE:
            require(note is None and not flags&4,"BOLT metadata")
            note=digest(raw[offset:offset+size])
    require(note and ".text" in executable,"missing BOLT text or note")
    return dict(compiler=digest(raw),code=executable,note=note)


def verify(d,trace,meta):
    q=d["files"]
    require(d["format"]==1 and d["script"]==digest(Path(__file__).read_bytes()) and set(q)==set(PATHS),
            "ELF inputs")
    require(q["matched"]["compiler"]==meta["compiler"]["wide_old"]
            and q["alternate"]["compiler"]=="646c546171888dc696b63584f3b08403afff9fa65b17a17b27b14669fa274d33"
            and q["alternate"]["note"]!=q["matched"]["note"]
            and q["alternate"]["code"]==q["matched"]["code"],"BOLT path control")
    for k,record in trace["profiles"].items():
        require(q[k]["compiler"]==record["tuned"][2],"wrong repeated ELF")
    for k,rec in q.items():
        require(".text" in rec["code"] and len(rec["note"])==64 and
                all(len(t["digest"])==64 and t["size"]>0 and t["address"]>=0
                    for t in rec["code"].values()),"section data")
    for k in ("generic","wide"):
        rep=q[k+"_repeat"]
        print(k,len(rep["code"]),"executable sections, same code on repeat",q[k]["code"]==rep["code"])


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("work",type=Path)
    p.add_argument("output",type=Path)
    o=p.parse_args()
    doc=dict(format=1,script=digest(Path(__file__).read_bytes()),
             files={k:sections((o.work/base/"cc1plus").read_bytes()) for k,base in PATHS.items()})
    save(o.output,doc)
