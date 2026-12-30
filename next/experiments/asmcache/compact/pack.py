#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Lossless A + B/A + C/B storage experiment. Never writes the input generations."""
from argparse import ArgumentParser
from dataclasses import dataclass
import json
import os
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns as now
import zlib

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import snapshot as s
import verify_cache as v
import run_cache as r
from boundary import FRAME,LIMIT,digest,layout,prefixes,require,source

LEVEL=1
MAGIC=b"frame-delta-1\n"
ENTRY=struct.Struct("<IB")    # index, bit 0: fresh header, bit 1: fresh payload
BOUNDS={"state.z":LIMIT+5000000+len(MAGIC),"assembly.z":LIMIT,"events.z":16<<20}
NAMES={*BOUNDS,"manifest.json","complete"}


@dataclass(frozen=True)
class Generation:
    snap: s.Snapshot
    manifest: bytes
    stamp: str


def number(x):
    return type(x) is int and x>0


def signature(data):
    return [len(data),digest(data)]


def parts(snap):
    return snap.state,snap.assembly,snap.events


def records(state):
    """Inputs have passed boundary.frames(). Preserve the entire native header."""
    data=memoryview(state)
    pos=0
    while pos<len(data):
        header=FRAME.unpack_from(data,pos)
        pos+=FRAME.size
        yield header,data[pos:pos+header[0]]
        pos+=header[0]


def shifted(old,stats):
    changes={c["index"]:c for c in stats["changes"]}
    require(0<len(changes)==len(stats["changes"])<=32,"edit list")
    shift=0
    for header,text in records(old.state):
        i,a,b=header[3:6]
        x=a+shift
        if i in changes:
            c=changes.pop(i)
            require((a,b,x)==(c["start"],c["end"],c["trial_start"]),"frame offsets")
            shift=c["trial_end"]-b
        yield (*header[:4],x,b+shift,*header[6:]),text
    require(not changes and stats["new_cut"]-stats["old_cut"]==shift,"missing change or shift")


def encode_state(old,new,stats):
    """Preserve any exception, including metadata or GIMPLE far beyond the edit."""
    out=bytearray(MAGIC)
    headers=payloads=0
    for (predicted,before),(actual,after) in zip(shifted(old,stats),records(new.state),strict=True):
        require(predicted[3:6]==actual[3:6],"inconsistent frame boundaries")
        flags=int(predicted!=actual) | (2 if before!=after else 0)
        if flags:
            out.extend(ENTRY.pack(actual[3],flags))
            if flags&1:
                headers+=1
                out.extend(FRAME.pack(*actual))
            if flags&2:
                payloads+=1
                out.extend(after)
    return out,dict(header_exceptions=headers,payload_exceptions=payloads)


def decode_state(old,patch,stats):
    require(patch.startswith(MAGIC),"wrong state patch")
    pos=len(MAGIC)
    output=bytearray()
    for header,payload in shifted(old,stats):
        if pos<len(patch):
            require(pos+ENTRY.size<=len(patch),"short state entry")
            i,flags=ENTRY.unpack_from(patch,pos)
            require(i>=header[3] and 1<=flags<=3,"state entry order or flags")
            if i==header[3]:
                pos+=ENTRY.size
                if flags&1:
                    require(pos+FRAME.size<=len(patch),"truncated frame")
                    fresh=FRAME.unpack_from(patch,pos)
                    require(fresh!=header and fresh[3:6]==header[3:6],"invalid replacement header")
                    header=fresh
                    pos+=FRAME.size
                if flags&2:
                    end=pos+header[0]
                    require(pos<end<=len(patch),"truncated GIMPLE")
                    fresh=memoryview(patch)[pos:end]
                    require(fresh!=payload,"redundant payload")
                    payload=fresh
                    pos=end
        require(len(payload)==header[0] and len(output)+FRAME.size+len(payload)<LIMIT,
                "state payload length")
        output.extend(FRAME.pack(*header))
        output.extend(payload)
    require(pos==len(patch),"extra state data")
    return bytes(output)


def decode_assembly(old,patch,stats):
    segments=[]
    left=right=cursor=last=0
    for c in stats["changes"]:
        i,a,b,x,y=(c[k] for k in ("index","start","end","trial_start","trial_end"))
        require(all(number(k) for k in (i,b,y)) and type(a) is int and type(x) is int
                and last<i<=len(old.index) and (a,b)==old.index[i-1]
                and left<=a and x-right==a-left and x<y<LIMIT,"assembly ranges")
        end=cursor+y-x
        require(end<=len(patch),"truncated body")
        segments.extend((memoryview(old.assembly)[left:a],memoryview(patch)[cursor:end]))
        last,left,right,cursor=i,b,y,end
    require(cursor==len(patch) and 0<right+len(old.assembly)-left<LIMIT,"assembly patch length")
    segments.append(memoryview(old.assembly)[left:])
    return b"".join(segments)


def write_file(path,data):
    with path.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def sync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write(root,key,parent,snap,manifest,stats):
    s.private(root)
    require(key in ("A","B","C") and (key=="A")==(parent is None)
            and (stats is None)==(parent is None),"invalid generation")
    require(not (root/key).exists(),"refuse overwrite")
    require(digest(manifest)==snap.seal and s.canonical(json.loads(manifest))==manifest,
            "original manifest changed")
    origin=json.loads(manifest)
    require(origin["slot"]==key and origin["parent"]==(parent.snap.seal if parent else None)
            and origin["parts"]==s.fields(parts(snap)),"unrelated original")
    info={}
    if parent:
        old=parent.snap
        layout(old.index,snap.index,stats)
        state,info=encode_state(old,snap,stats)
        assembly=b"".join(snap.assembly[c["trial_start"]:c["trial_end"]] for c in stats["changes"])
        require(decode_assembly(old,assembly,stats)==snap.assembly,"other assembly changed")
        require(decode_state(old,state,stats)==snap.state,"state delta mismatch")
        blobs=(state,assembly,snap.events)
    else:
        blobs=parts(snap)
    entries={}
    with TemporaryDirectory(dir=root,prefix=".partial-") as tmp:
        stage=Path(tmp)
        for (name,limit),blob in zip(BOUNDS.items(),blobs,strict=True):
            require(0<len(blob)<limit,"oversized delta")
            compressed=zlib.compress(blob,LEVEL)
            write_file(stage/name,compressed)
            entries[name]=[signature(blob),signature(compressed)]
        meta=s.canonical(dict(format=1,slot=key,previous=parent.stamp if parent else None,
                              origin=origin,entries=entries,transition=stats))
        stamp=digest(meta)
        write_file(stage/"manifest.json",meta)
        write_file(stage/"complete",stamp.encode()+b"\n")
        sync_dir(stage)
        stage.rename(root/key)
        sync_dir(root)
    return Generation(snap,manifest,stamp),dict(**info,
        compact_payload_z=sum(e[1][0] for e in entries.values()),
        fragments={name:e[0][0] for name,e in entries.items()})


def inflate(path,entry,limit):
    require(type(entry) is list and len(entry)==2 and all(
        type(part) is list and len(part)==2 and number(part[0]) and s.sha(part[1]) for part in entry),
        "bad compression metadata")
    raw,zipinfo=entry
    require(raw[0]<limit and zipinfo[0]<limit+(1<<20),"excessive stream size")
    data=s.read(path,limit+(1<<20))
    require(signature(data)==zipinfo,"damaged compressed file")
    stream=zlib.decompressobj()
    try:
        result=stream.decompress(data,raw[0]+1)
    except zlib.error as exc:
        raise ValueError("invalid zlib stream") from exc
    require(stream.eof and not stream.unused_data and not stream.unconsumed_tail
            and signature(result)==raw,"truncated, oversized or trailing zlib stream")
    return result


def restore(root,key,parent,row,inputs):
    require(key in ("A","B","C") and (key=="A")==(parent is None),"missing parent")
    folder=root/key
    s.private(root)
    s.private(folder)
    require({f.name for f in folder.iterdir()}==NAMES,"incomplete compact generation")
    raw=s.read(folder/"manifest.json",65536)
    stamp=digest(raw)
    require(s.read(folder/"complete",128)==stamp.encode()+b"\n","bad compact seal")
    m=json.loads(raw)
    require(type(m) is dict and set(m)=={"format","slot","previous","origin","entries","transition"}
            and s.canonical(m)==raw and type(m["format"]) is int and m["format"]==1
            and m["slot"]==key and type(m["entries"]) is dict and set(m["entries"])==set(BOUNDS),
            "unknown compact manifest")
    require(m["previous"]==(parent.stamp if parent else None),"stale compact parent")
    original=m["origin"]
    meta=s.header(key,row["context"],inputs[key],parent.snap.seal if parent else None)
    manifest=s.canonical(original)
    require(digest(manifest)==row["seal"] and set(original)=={*meta,"parts","receipt"}
            and all(original[k]==v for k,v in meta.items())
            and row["source"]==meta["source"] and row["parent"]==meta["parent"],
            "unexpected original generation")
    blobs=tuple(inflate(folder/name,m["entries"][name],limit) for name,limit in BOUNDS.items())
    stats=m["transition"]
    require(s.canonical(stats)==s.canonical(row["replay"]),"stale transition")
    if parent:
        state=decode_state(parent.snap,blobs[0],stats)
        assembly=decode_assembly(parent.snap,blobs[1],stats)
        blobs=state,assembly,blobs[2]
    require(s.fields(blobs)==original["parts"] and sum(map(len,blobs))==row["bytes"],
            "reconstructed bytes differ")
    s.receipt_ok(original["receipt"],blobs[1])
    require(original["receipt"]==dict(**row["control"],asm=row["control_asm"])
            and row["control"]==row["recording"] and row["control_asm"]==row["recorded_asm"],
            "invalid controls")
    index,spans=s.inspect(blobs,inputs[key])
    snap=s.Snapshot(*blobs,index,spans,row["seal"])
    if parent:
        require(row["candidate"]==row["control"] and row["joined_asm"]==row["control_asm"],
                "replay control")
        v.replay(parent.snap,snap,inputs["A" if key=="B" else "B"],inputs[key],stats)
    else:
        require(stats is None,"baseline cannot be a replay")
    return Generation(snap,manifest,stamp)


def report_rows(docs):
    """Read the existing v1 reports without taking paths from them."""
    profile=docs[0]["profile"]
    require(profile["archive"]==prefixes.ARCHIVE_SHA and profile["plan"]==prefixes.PLAN_SHA
            and profile["scripts"]==r.scripts() and profile["generated"]==digest(source()),
            "report input identity")
    rows={}
    for d in docs:
        step=d["step"]
        require(d["format"]==1 and d["profile"]==profile and step in ("A","B","C","all")
                and set(d["rows"])==set("ABC" if step=="all" else step)
                and not rows.keys()&d["rows"].keys(),"wrong or duplicate report")
        rows.update(d["rows"])
    require(set(rows)==set("ABC"),"incomplete reports")
    headers=rows["A"]["headers"]
    ctx=digest(s.canonical(dict(profile=profile,headers=headers)))
    require(s.sha(headers) and all(row["context"]==ctx and row["headers"]==headers
                                  for row in rows.values()),"different compilation contexts")
    return rows


def filesizes(path):
    files=[f.stat() for f in path.iterdir()]
    return sum(st.st_size for st in files),sum(st.st_blocks*512 for st in files)


def pack(original,root,inputs,docs):
    require(not root.exists() and not root.resolve().is_relative_to(original.resolve()),
            "need an unused compact path outside the original store")
    rows=v.verify(original,inputs,docs)
    report_rows(docs)
    root.mkdir(mode=0o700)
    results={}
    previous=None
    for key in "ABC":
        row=rows[key]
        start=now()
        snap=s.load(original,key,row["context"],inputs[key],previous.snap.seal if previous else None)
        manifest=s.read(original/key/"manifest.json",65536)
        require(snap.seal==row["seal"],"source snapshot changed")
        loaded=now()
        # Isolate the contribution of generic compression from explicit reuse.
        whole=sum(len(zlib.compress(blob,LEVEL)) for blob in parts(snap))
        compressed=now()
        previous,details=write(root,key,previous,snap,manifest,row["replay"])
        saved=now()
        length,allocated=filesizes(original/key)
        results[key]=dict(**details,source_files=length,source_allocated=allocated,
                          source_load_ns=loaded-start,independent_payload_z=whole,
                          independent_compress_ns=compressed-loaded,encode_and_sync_ns=saved-compressed)
    return results


def reopen(root,inputs,docs,original=None):
    """No writer's in-memory frame or blob is reused here."""
    rows=report_rows(docs)
    previous=None
    result={}
    for key in "ABC":
        start=now()
        current=restore(root,key,previous,rows[key],inputs)
        end=now()
        n,allocated=filesizes(root/key)
        expected={**dict(zip(s.PARTS,parts(current.snap),strict=True)),
                  "manifest.json":current.manifest,"complete":current.snap.seal.encode()+b"\n"}
        if original is not None:
            for name,actual in expected.items():
                require(s.read(original/key/name)==actual,f"{key}: different restored {name}")
        result[key]=dict(original_bytes=sum(map(len,expected.values())),compact_files=n,
                         compact_allocated=allocated,restore_and_check_ns=end-start,
                         compared_files=len(expected) if original is not None else 0,
                         seal=current.snap.seal,compact_seal=current.stamp)
        previous=current
    return result


def run(root,inputs,docs,original=None):
    written=pack(original,root,inputs,docs) if original is not None else {}
    rows=reopen(root,inputs,docs,original)
    sums=["original_bytes","compact_files","compact_allocated","compared_files"]
    if original is not None:
        for k in rows:
            rows[k].update(written[k])
            require(rows[k]["source_files"]==rows[k]["original_bytes"],"original byte count")
        sums.extend(("source_allocated","independent_payload_z","compact_payload_z"))
    total={key:sum(row[key] for row in rows.values()) for key in sums}
    return dict(format=1,codec="zlib-1",rows=rows,total=total)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("compact",type=Path,help="fresh destination, or an existing one to check")
    cli.add_argument("reports",nargs="+",type=Path,help="the same reports used by verify_cache.py")
    cli.add_argument("--from-store",type=Path,help="read original snapshots, create and compare compact storage")
    args=cli.parse_args()
    os.umask(0o077)
    try:
        result=run(args.compact,r.versions(v.original(args.archive)),
                   [json.loads(f.read_bytes()) for f in args.reports],args.from_store)
    except (OSError,ValueError,TypeError,IndexError,KeyError,RecursionError,OverflowError) as exc:
        cli.exit(2,f"asmcache compact refused: {exc}\n")
    print(s.canonical(result).decode(),end="")
