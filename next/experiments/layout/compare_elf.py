#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare two private ELF64 builds at successive stages. Never edit either input."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import struct


def require(flag,message):
    if not flag:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def sections(blob):
    # These are local ELF64, little-endian GCC builds. Extended indices are out of scope.
    require(blob[:6]==b"\x7fELF\x02\x01" and struct.unpack_from("<H",blob,18)[0]==62,"expected amd64")
    start,=struct.unpack_from("<Q",blob,40)
    size,n,idx=struct.unpack_from("<3H",blob,58)
    require(size==64 and 0<idx<n and start+size*n<=len(blob),"invalid section directory")
    rows=[struct.unpack_from("<IIQQQQIIQQ",blob,start+i*size) for i in range(n)]
    a,b=rows[idx][4:6]
    names=blob[a:a+b]
    result={}
    for name,kind,flags,_,pos,length,*rest in rows:
        if kind==8 or not flags&2 or not length:
            continue
        require(0<name<len(names) and pos+length<=len(blob),"section range")
        label=names[name:names.index(0,name)].decode()
        require(label not in result and label.startswith("."),"duplicate section")
        result[label]=memoryview(blob)[pos:pos+length]
    return result


def fingerprint(raw):
    # Check the generated 16-byte array verbatim. No rewriting, signing or substitution.
    items=re.findall(rb"\b0x([0-9a-fA-F]{1,2})\b",raw)
    require(b"executable_checksum[16]" in raw and len(items)==16,"generated checksum")
    return bytes(int(x,16) for x in items)


def compare(first,second,one,two):
    doc=dict(left=digest(first),right=digest(second),sections={})
    before,after=sections(first),sections(second)
    ids=[fingerprint(code) for code in (one,two)]
    doc["id_equal"]=ids[0]==ids[1]
    for name in sorted(set(before)|set(after)):
        x,y=before.get(name,b""),after.get(name,b"")
        entry=dict(left=digest(x),right=digest(y),sizes=[len(x),len(y)])
        doc["sections"][name]=entry
        if entry["left"]!=entry["right"] and len(x)==len(y):
            # Skip equal pages and count literal byte differences in the others.
            count=0
            page=65536
            for pos in range(0,len(x),page):
                a,b=bytes(x[pos:pos+page]),bytes(y[pos:pos+page])
                if a!=b:
                    count+=sum(u!=v for u,v in zip(a,b))
            entry["bytes"]=count
        if name==".rodata":
            a,b=bytes(x),bytes(y)
            i,j=a.find(ids[0]),b.find(ids[1])
            entry["located"]=i>=0 and j>=0
            entry["id_only"]=(i>=0 and i==j and a[:i]==b[:j] and a[i+16:]==b[j+16:]
                              and not doc["id_equal"])
    require({".rodata",".text"}<=doc["sections"].keys(),"missing program sections")
    return doc


def inspect(layout):
    root,base,engine,installed=layout
    native=Path(root)/"optimized/gcc"
    extra=Path(base)
    return [(native/"cc1plus",native/"cc1plus-checksum.cc"),(extra/"cc1plus",extra/"cc1plus-checksum.cc"),
            (Path(engine),extra/"cc1plus-checksum.cc"),(Path(installed),extra/"cc1plus-checksum.cc")]


def run(first,second):
    result=dict(format=1,script=digest(Path(__file__).read_bytes()),pairs={})
    # Report whether the profile argument accounts for the options difference, without saving paths.
    flags=[(Path(row[0])/"optimized/gcc/checksum-options").read_bytes() for row in (first,second)]
    def replace(raw):
        fixed,n=re.subn(rb"(?<!\S)-fprofile-use=\S+",b"-fprofile-use=PROFILE",raw)
        require(n==1,"unexpected profile argument")
        return fixed
    result["flags"]=dict(equal=flags[0]==flags[1],others_equal=replace(flags[0])==replace(flags[1]))
    for name,(p,x),(q,y) in zip(("native","combined","bolt","package"),inspect(first),inspect(second),strict=True):
        d=compare(p.read_bytes(),q.read_bytes(),x.read_bytes(),y.read_bytes())
        diff=[(k,v.get("bytes")) for k,v in d["sections"].items() if v["left"]!=v["right"]]
        print(name,"changed",diff[:18],"ID only in .rodata",d["sections"][".rodata"]["id_only"],flush=True)
        result["pairs"][name]=d
    print(result["flags"])
    return result


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for key in ("original","rebuilt"):
        cli.add_argument("--"+key,type=Path,nargs=4,required=True,metavar=("NATIVE","COMBINED","BOLT","PACKAGE"))
    cli.add_argument("report",type=Path)
    opts=cli.parse_args()
    doc=run(opts.original,opts.rebuilt)
    with opts.report.open("x") as out:
        json.dump(doc,out,sort_keys=True,indent=2)
        out.write("\n")
