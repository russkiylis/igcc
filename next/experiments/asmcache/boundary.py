# SPDX-License-Identifier: GPL-3.0-or-later
"""Join only at the first skipped expand gate. The result still needs a full control."""
from pathlib import Path
import re
import struct
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"checkpoint"))
import compose
from ranges import POISON,LIMIT,predict,regions,spans
from rebuild import TOOL,compiler,digest,edit,group,prefixes,require,run,unpack
from driver import ENV,Product

PIN="1adf5fc09dbc7c692cb91d8f87f8aa393f13e4ffd547bde588b28a883e5f0e36"
# functions/delta.cc uses the native GCC plugin ABI. Only Linux x86-64 is supported.
FRAME=struct.Struct("<IiiIqqiiiiII")
BOUNDARY='check(fprintf(events, "checkpoint %u\\n", index_) > 0, "checkpoint report");'
CUT='''check(fprintf(events, "checkpoint %u %ld %ld\\n", index_, current.from, here)
                  > 0, "checkpoint report");'''


def source():
    original=compose.source()
    require(digest(original)==PIN,"different checkpoint plugin")
    text=compose.change(original.decode(),BOUNDARY,CUT)
    anchor="FILE *state, *events;"
    return compose.change(text,anchor,'static_assert(sizeof(Frame) == 56, "frame ABI");\n'+anchor).encode()


def frames(data,asm_size):
    """Validate all record boundaries before giving the cache file to GCC."""
    require(0<len(data)<LIMIT and 0<asm_size<LIMIT,"snapshot size")
    index=[]
    offset=prev=0
    while offset<len(data):
        require(len(index)<1000000 and offset+FRAME.size<=len(data),"short frame")
        size,lo,hi,i,a,b,uid,next_uid,entry,exit_,_,_=FRAME.unpack_from(data,offset)
        offset+=FRAME.size+size
        require(i==len(index)+1 and size>0 and offset<=len(data)
                and prev<=a<b<=asm_size,"incomplete frame or assembly range")
        require(0<=lo<=hi<lo+(1<<20) and 0<=uid<next_uid<uid+(1<<20)
                and entry in (0,1) and exit_ in (0,1),"bad frame counters")
        index.append((a,b))
        prev=b
    return index


def lines(data):
    require(0<len(data)<(16<<20) and data.endswith(b"\n") and b"\0" not in data,
            "incomplete event stream")
    return data.decode("ascii").splitlines()


def recorded(data,index,nlines):
    rows=lines(data)
    require(rows.pop()==f"done {len(index)} 0","incomplete recording")
    return spans(rows,len(index),nlines)


def layout(old,new,stats):
    """The fresh full capture must agree with every replayed frame boundary."""
    first=stats["first_skipped"]
    require(1<first==stats["through"]+1<=len(old)==len(new)
            and old[first-1][0]==stats["old_cut"] and new[first-1][0]==stats["new_cut"],
            "fresh checkpoint mismatch")
    changed={c["index"]:c for c in stats["changes"]}
    require(0<len(changed)==len(stats["changes"]) and all(0<i<first for i in changed),
            "invalid changed frame")
    shift=0
    for i,((a,b),(c,d)) in enumerate(zip(old,new,strict=True),1):
        require(c==a+shift,"fresh frame start mismatch")
        if i in changed:
            event=changed[i]
            require((a,b,c,d)==(event["start"],event["end"],event["trial_start"],event["trial_end"]),
                    "fresh changed frame mismatch")
            shift=d-b
        else:
            require(d==b+shift,"fresh frame end mismatch")


def numbers(row,count):
    fields=row.split(" ")
    require(len(fields)==count and all(re.fullmatch("[0-9]{1,15}",f) for f in fields),
            "malformed event")
    return tuple(map(int,fields))


def join(before,partial,index,data,through):
    """Reconcile changed frames and *all* intervals up to the first omission."""
    require(0<len(before)<LIMIT and 0<len(partial)<LIMIT
            and POISON not in before and partial.count(POISON)==1,"incomplete partial assembly")
    rows=lines(data)
    require(not rows[0].startswith("continued "),"checkpoint refused reuse")
    require(3<=len(rows)<=34 and rows[-1]==f"done {len(index)} {len(rows)-2}"
            and rows[-2].startswith("checkpoint "),"missing checkpoint or final count")
    first,old_cut,new_cut=numbers(rows[-2][len("checkpoint "):],3)
    require(1<=through<first==through+1<=len(index) and old_cut==index[first-1][0]
            and 0<old_cut<len(before) and 0<new_cut<=partial.index(POISON),"wrong first skipped frame")
    changed=[numbers(row,5) for row in rows[:-2]]
    for i,a,b,c,d in changed:
        require(1<=i<first and (a,b)==index[i-1] and b<=old_cut and d<=new_cut,
                "edit outside registered frame")
    details=regions(before[:old_cut],partial,changed,first,len(index))
    end_old,end_new=changed[-1][2],changed[-1][4]
    # The old experiment stopped comparing at the last replacement.  The fresh
    # stream can include more complete functions and directives before the cut.
    require(before[end_old:old_cut]==partial[end_new:new_cut],
            "untracked bytes after final replacement")
    size=new_cut+len(before)-old_cut
    require(0<size<LIMIT,"oversized join")
    result=partial[:new_cut]+before[old_cut:]
    require(len(result)==size and POISON not in result,"invalid assembly join")
    return result,dict(first_skipped=first,omitted=len(index)-first+1,
                       through=through,old_cut=old_cut,new_cut=new_cut,
                       checked_gap=old_cut-end_old,changes=details)
