#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Private experiment. Stable toolchain and input tree during each invocation.

A direct hit rechecks all observed searches and all positive input bytes. The
only permitted source difference is in the recorded, discarded decimal tokens
of a single designated header. Always follow with an independent full build.
"""
from pathlib import Path
import errno
import json
import os
import stat
from tempfile import TemporaryDirectory

from store import (HEX, NAME, canonical, dependencies, digest, identity,
                   mask, need, parse, private, read)


def queries(data):
    rows=data.split(b"\0")
    need(3<len(rows)<=100000 and rows[0]==b"lookups 1" and rows[-1]==b""
         and rows[-2]==b"end %d"%(len(rows)-3),"truncated search log")
    names=sorted(set(rows[1:-2]))
    need(all(s[:1] in (b"i",b"h",b"p") and NAME.fullmatch(s[1:])
             and len(s)<=4097 for s in names),"unsupported search")
    return names


def inspect(names,dep,header):
    selected=header.stat()
    target=selected.st_dev,selected.st_ino
    need(stat.S_ISREG(selected.st_mode) and selected.st_nlink==1,"ambiguous selected file")
    main=dependencies(dep)[0].stat()
    primary=(main.st_dev,main.st_ino)
    mapped={}
    aliases=[]
    same_size=set()
    seen=set()
    for item in names:
        kind,path=item[:1],item[1:]
        try:
            st=os.stat(path)
        except OSError as error:
            need(error.errno in (errno.ENOENT,errno.ENOTDIR),"unsupported negative search")
            aliases.append(error.errno)
            continue
        key=st.st_dev,st.st_ino
        base=(st.st_mode,st.st_uid,st.st_gid,*key)
        if kind==b"i":
            need(stat.S_ISDIR(st.st_mode),"include path is not a directory")
            aliases.append(base)
            continue
        need(kind==b"h" and stat.S_ISREG(st.st_mode),"PCH or non-regular input")
        if key not in mapped:
            need(st.st_size<=64<<20,"large input")
            with open(path,"rb") as f:
                data=f.read()
                need(len(data)==st.st_size and identity(os.fstat(f.fileno()))==identity(st),
                     "input changed during lookup")
            # The compiler driver only tracks the preprocessor's inputs.
            need(not any(x in data for x in (b".incbin",b".include ",b"pragma GCC dependency")),
                 "additional input outside this test")
            if key==target:
                need(b"__TIMESTAMP__" not in data and not data.startswith(b"\xef\xbb\xbf"),
                     "timestamp or BOM in selected input")
                actual=data
                mapped[key]=(*base,"selected")
            else:
                effective=data.removeprefix(b"\xef\xbb\xbf")
                if len(effective)==selected.st_size:
                    # has_unique_contents can skip equal files based on mtime.
                    # Reject the entire size class if the selected bytes coincide.
                    same_size.add(digest(effective))
                if key==primary:
                    need(data.count(b"__TIMESTAMP__")==0,"timestamp in primary input")
                    mapped[key]=(*base,"main",digest(data))
                else:
                    # ctime can change after an xattr update. The bytes are
                    # always reread, ctime is checked within each read, and
                    # GCC's once-only comparison uses mtime.
                    mapped[key]=(*base,st.st_mtime_ns,digest(data))
        aliases.append(mapped[key])
    need(target in mapped and digest(actual) not in same_size,"missing or duplicate selected file")
    for name in dependencies(dep):
        st=name.stat()
        seen.add((st.st_dev,st.st_ino))
    need(seen<=mapped.keys() and target in seen,"unobserved dependency")
    return actual,digest(canonical(aliases)),target


def put(folder,action,dep,header,events,search,output):
    private(folder)
    need(HEX.fullmatch(action) and output,"action")
    names=queries(search)
    data,fingerprint,key=inspect(names,dep,header)
    ranges=parse(events)
    raw=digest(data)
    normalized=raw
    slots=[]
    if key in ranges:
        size,slots=ranges[key]
        need(size==len(data),"trace size")
        try:
            normalized=mask(data,slots)
        except ValueError:
            slots=[]
    # Keep a single candidate for previously unseen values, plus a direct
    # version for every full input. Never traverse a growing history on a miss.
    spec=dict(version=1,action=action,selected=digest(os.fsencode(header.resolve(strict=True))),
              search=digest(search),deps=digest(dep),raw=raw,normalized=normalized,
              slots=slots,inputs=fingerprint,output=digest(output))
    meta=canonical(spec)
    k=digest(meta)
    entry=folder/k
    if not entry.exists():
        with TemporaryDirectory(dir=folder,prefix=".incomplete-") as tmp:
            path=Path(tmp)
            for n,b in (("meta",meta),("output",output),("dep",dep),("search",search),
                        ("selected",data)):
                (path/n).write_bytes(b)
            os.rename(path,entry)
    for label in (raw,"latest"):
        dest=folder/(action+"-"+label)
        with TemporaryDirectory(dir=folder,prefix=".ref-") as tmp:
            cur=Path(tmp)/"id"
            cur.write_text(k)
            os.replace(cur,dest)


def get(folder,action,header):
    private(folder)
    need(HEX.fullmatch(action),"action")
    raw=digest(read(header)[0])
    ptr=folder/(action+"-"+raw)
    if not ptr.exists():
        ptr=folder/(action+"-latest")
        if not ptr.exists():
            return None
    idx=read(ptr,64)[0].decode()
    need(HEX.fullmatch(idx),"invalid reference")
    entry=folder/idx
    private(entry)
    meta=read(entry/"meta")[0]
    need(digest(meta)==idx,"corrupt manifest")
    m=json.loads(meta)
    need(m["version"]==1 and m["action"]==action,"wrong command")
    if m["selected"]!=digest(os.fsencode(header.resolve(strict=True))):
        return None
    old=read(entry/"selected")[0]
    need(digest(old)==m["raw"],"stored header changed")
    exact=m["raw"]==raw
    slots=m["slots"]
    if not exact:
        if not slots or len(old)!=header.stat().st_size:
            return None
        need(mask(old,slots)==m["normalized"],"incorrect range key")
        try:
            if mask(read(header)[0],slots)!=m["normalized"]:
                return None
        except ValueError:
            return None
    search=read(entry/"search")[0]
    dep=read(entry/"dep")[0]
    need(digest(search)==m["search"] and digest(dep)==m["deps"],"changed input list")
    data,observed,_=inspect(queries(search),dep,header)
    if digest(data)!=raw or observed!=m["inputs"]:
        return None
    output=read(entry/"output",512<<20)[0]
    need(output and digest(output)==m["output"],"corrupt output")
    return ("exact" if exact else "skipped"),output,dep
