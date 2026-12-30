# SPDX-License-Identifier: GPL-3.0-or-later
"""Immutable local research snapshots. No object file or executable is cached."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory

from boundary import LIMIT,POISON,Product,digest,frames,recorded,require

PARTS=("state.bin","assembly.bin","events.bin")
FORMAT=1


def canonical(value):
    return (json.dumps(value,separators=(",",":"),sort_keys=True,allow_nan=False)+"\n").encode()


def sha(value):
    return isinstance(value,str) and re.fullmatch("[0-9a-f]{64}",value)


def private(path):
    st=path.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid()
            and not (st.st_mode & 0o077),"need a private cache directory")


def read(path,limit=LIMIT):
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as src:
        st=os.fstat(src.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_uid==os.getuid()
                and 0<st.st_size<limit,"invalid snapshot file")
        blob=src.read(st.st_size+1)
        require(len(blob)==st.st_size,"snapshot changed during read")
        return blob


def checked(control,assembly,product,other):
    control.success()
    product.success()
    product.check(control)
    require(not control.diagnostics and b".gch" not in control.deps,
            "unsupported diagnostics or PCH")
    require(0<len(assembly)<LIMIT and POISON not in assembly and assembly==other,
            "independent assembly mismatch")
    return {**control.signatures(),"asm":digest(assembly)}


@dataclass(frozen=True)
class Snapshot:
    state: bytes
    assembly: bytes
    events: bytes
    index: list
    spans: list
    seal: str


def header(slot,context,source,parent):
    require(slot in ("A","B","C") and sha(context) and source,"bad snapshot identity")
    require((slot=="A" and parent is None) or (slot!="A" and sha(parent)),
            "missing predecessor")
    return dict(format=FORMAT,slot=slot,context=context,source=digest(source),parent=parent)


def inspect(blobs,source):
    state,assembly,events=blobs
    require(POISON not in assembly,"partial snapshot")
    index=frames(state,len(assembly))
    return index,recorded(events,index,len(source.splitlines()))


def fields(blobs):
    return {key:[len(b),digest(b)] for key,b in zip(PARTS,blobs,strict=True)}


def receipt_ok(receipt,assembly):
    require(isinstance(receipt,dict) and set(receipt)=={"status","stderr","obj","deps","asm"}
            and type(receipt["status"]) is int and receipt["status"]==0
            and receipt["stderr"]==digest(b"") and receipt["asm"]==digest(assembly)
            and sha(receipt["deps"]) and sha(receipt["obj"]),"unverified snapshot")


def save(root,slot,context,source,parent,blobs,control,ordinary_s,recording,trial=None):
    """The B and C receipts require a verified replay as well as a fresh recording."""
    private(root)
    meta=header(slot,context,source,parent)
    require(not (root/slot).exists(),"immutable snapshot exists")
    require((trial is None)==(slot=="A"),"missing replay control")
    if trial is not None:
        checked(control,ordinary_s,*trial)
    receipt=checked(control,ordinary_s,recording,blobs[1])
    receipt_ok(receipt,blobs[1])
    inspect(blobs,source)
    manifest=canonical(dict(**meta,receipt=receipt,parts=fields(blobs)))
    seal=digest(manifest)
    with TemporaryDirectory(prefix=".partial-",dir=root) as tmp:
        stage=Path(tmp)
        for name,blob in [*zip(PARTS,blobs,strict=True),("manifest.json",manifest),
                          ("complete",seal.encode()+b"\n")]:
            with (stage/name).open("xb") as f:
                f.write(blob)
                f.flush()
                os.fsync(f.fileno())
        stage.rename(root/slot)
    return seal


def load(root,slot,context,source,parent):
    private(root)
    meta=header(slot,context,source,parent)
    path=root/slot
    private(path)
    require({p.name for p in path.iterdir()}=={*PARTS,"manifest.json","complete"},
            "incomplete snapshot")
    raw=read(path/"manifest.json",65536)
    seal=digest(raw)
    require(read(path/"complete",128)==seal.encode()+b"\n","incomplete manifest")
    manifest=json.loads(raw)
    require(isinstance(manifest,dict) and set(manifest)=={*meta,"parts","receipt"}
            and all(manifest[k]==v for k,v in meta.items()) and canonical(manifest)==raw,
            "stale snapshot identity")
    blobs=tuple(read(path/k,16<<20 if k=="events.bin" else LIMIT) for k in PARTS)
    require(fields(blobs)==manifest["parts"],"snapshot length or digest mismatch")
    receipt_ok(manifest["receipt"],blobs[1])
    index,spans=inspect(blobs,source)
    return Snapshot(*blobs,index,spans,seal)
