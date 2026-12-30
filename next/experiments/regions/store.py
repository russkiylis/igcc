#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Disposable, checked disk cache for a controlled compiler experiment only.

The runner freezes the driver, working directory, options, negative lookups and
environment. Re-read every input. Identical -E output alone is insufficient.
Never intercept ordinary builds or load a cached GCC heap.
"""
from collections import defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory

DECIMAL=re.compile(rb"[1-9][0-9]{0,17}")
NAME=re.compile(rb"[-+a-zA-Z0-9_./]+")
HEX=re.compile("[0-9a-f]{64}")


def need(ok,message):
    if not ok:
        raise ValueError(message)


def digest(b):
    return sha256(b).hexdigest()


def canonical(data):
    return json.dumps(data,sort_keys=True,separators=(",",":")).encode()


def read(path,limit=64<<20):
    st=path.lstat()
    need(stat.S_ISREG(st.st_mode) and 0<=st.st_size<=limit,"unsupported input")
    data=path.read_bytes()
    need(len(data)==st.st_size and identity(st)==identity(path.lstat()),"changed input")
    return data,st


def identity(st):
    return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)


def parse(data):
    lines=data.splitlines()
    need(data.endswith(b"\n") and len(lines)>=2 and lines[0]==b"regions 1","trace header")
    files=defaultdict(list)
    ranges=defaultdict(list)
    counts=[0,0]
    for line in lines[1:-1]:
        row=line.split()
        need(row and row[0] in (b"f",b"d") and len(row)==(4 if row[0]==b"f" else 5)
             and all(x.isdigit() and len(x)<=20 for x in row[1:]),"trace record")
        dev,ino,*parts=map(int,row[1:])
        k=dev,ino
        if row[0]==b"f":
            counts[0]+=1
            files[k].append(parts[0])
        else:
            need(k in files,"unknown file")
            ranges[k].append(tuple(parts))
            counts[1]+=1
    need(lines[-1]==b"end %d %d"%tuple(counts) and counts[0],"incomplete trace")
    # Reject reuse for a file visited under two different macro environments.
    return {k:(files[k][0],v) for k,v in ranges.items() if k[1] and len(files[k])==1}


def mask(data,slots):
    # Files with line splices, CR conversion or trigraphs have a different
    # source-to-buffer mapping. Only plain digits of the exact original width.
    need(data.isascii() and not any(x in data for x in (b"\\",b"\r",b"\0",b"??"))
         and data.endswith(b"\n"),"complex source")
    buf=bytearray(data)
    last=0
    for off,width in slots:
        end=off+width
        need(type(off) is type(width) is int and 1<=width<=18 and last<off<end<len(buf)
             and DECIMAL.fullmatch(data[off:end])
             and data[off-1] in b" \t(=,{[" and data[end] in b" \t;),}]\n","decimal bounds")
        line=data[data.rfind(b"\n",0,off)+1:data.index(b"\n",end)]
        need(b"#" not in line and b"%:" not in line,"directive")
        buf[off:end]=b"\0"*width
        last=end
    return digest(buf)


def dependencies(dep):
    need(dep.startswith(b"file.o: ") and dep.endswith(b"\n"),"dependency target")
    raw=dep[8:-1].replace(b"\\\n",b" ")
    entries=raw.split()
    need(entries and len(entries)<50000 and b"\n" not in raw and
         all(NAME.fullmatch(n) and b".gch" not in n for n in entries),"complex dependencies")
    return [Path(n.decode()) for n in entries]


def snapshot(dep,target,trace=None):
    paths=dependencies(dep)
    target=target.resolve(strict=True)
    seen={}
    slot=None
    actual=None
    # Include every byte of every other input. Path spelling and order are
    # independently pinned by the full depfile and the preprocessor output.
    others=sha256()
    for path in paths:
        data,st=read(path.resolve(strict=True))
        key=st.st_dev,st.st_ino
        if path.resolve()==target:
            need(actual is None and st.st_nlink==1,"ambiguous input")
            actual=data
            if trace is not None and key in trace:
                size,slots=trace[key]
                need(size==len(data),"source changed")
                slot=slots
        else:
            ident=seen.setdefault(key,len(seen))
            others.update(canonical([str(path),str(path.resolve()),ident,digest(data)]))
    need(actual is not None,"missing selected dependency")
    return actual,others.hexdigest(),slot


def private(folder):
    st=folder.lstat()
    need(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and not (st.st_mode&0o077),
         "untrusted cache directory")


def save(directory,action,pre,dep,source,events,product):
    private(directory)
    need(HEX.fullmatch(action) and product,"record")
    src,others,slots=snapshot(dep,source,parse(events))
    try:
        slots=slots or []
        normalized=mask(src,slots)
    except ValueError:
        # Complex source stays exact-only.
        normalized=digest(src)
        slots=[]
    data=dict(schema=1,key=action,selected=digest(os.fsencode(source.resolve(strict=True))),pre=digest(pre),deps=digest(dep),other=others,
              normalized=normalized,slots=slots,output=digest(product),raw=digest(src))
    key=digest(canonical([action,data["pre"],data["deps"]]))
    dest=directory/key
    if dest.exists():
        return False  # Keep the older version. A collision costs a miss.
    with TemporaryDirectory(dir=directory,prefix=".entry-") as d:
        entry=Path(d)
        for n,b in (("output",product),("dep",dep),("input",src),("meta",canonical(data))):
            (entry/n).write_bytes(b)
        (entry/"complete").write_text(digest(canonical(data)))
        os.rename(entry,dest)
    return True


def load(directory,action,pre,dep,source):
    private(directory)
    key=digest(canonical([action,digest(pre),digest(dep)]))
    entry=directory/key
    if not entry.exists():
        return "miss",None
    private(entry)
    meta=read(entry/"meta")[0]
    need(read(entry/"complete")[0]==digest(meta).encode(),"partial entry")
    data=json.loads(meta)
    need(data["schema"]==1 and data["key"]==action and data["pre"]==digest(pre) and
         data["deps"]==digest(dep) and read(entry/"dep")[0]==dep,"identity mismatch")
    src,others,_=snapshot(dep,source)
    if others!=data["other"] or data["selected"]!=digest(os.fsencode(source.resolve(strict=True))):
        return "other-input",None
    before=read(entry/"input")[0]
    need(digest(before)==data["raw"],"source mismatch")
    exact=before==src
    if not exact:
        slots=data["slots"]
        if not slots or len(src)!=len(before):
            return "range-miss",None
        old=mask(before,slots)
        need(old==data["normalized"],"inconsistent ranges")
        try:
            if mask(src,slots)!=old:
                return "range-miss",None
        except ValueError:
            return "range-miss",None
    product=read(entry/"output",512<<20)[0]
    need(product and digest(product)==data["output"],"corrupt output")
    return ("exact" if exact else "skipped"),product
