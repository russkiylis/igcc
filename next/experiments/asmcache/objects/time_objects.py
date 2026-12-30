#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time the final B -> C stage only. Inputs already on disk, no retained ELF index."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
from subprocess import SubprocessError
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

import elf
import probe as p
from boundary import require,digest,LIMIT,TOOL

PAIRS=4


def full(src,out):
    run=p.r.run([TOOL,"-c",src,"-o",out],out.parent)
    require(not run.returncode and not run.stderr and not run.stdout,"full assembly failed")


def stage(root,cache,rows,assemble):
    """Check base and copy both known source intervals once, just like the complete C input."""
    require(len(rows["C"]["replay"]["changes"])==1,"one C edit required")
    change=rows["C"]["replay"]["changes"][0]
    src=p.previous_assembly(cache,"B",rows)
    old=src[change["start"]:change["end"]]
    base,ns=assemble(root,"B",src)
    require(digest(base)==rows["B"]["control"]["obj"],"B control mismatch")
    src=p.previous_assembly(cache,"C",rows)
    new=src[change["trial_start"]:change["trial_end"]]
    p.instructions(old,new,change)
    files={}
    for name,data in (("B.o",base),("before",old),("after",new),("sample.s",src)):
        file=root/name
        with file.open("xb") as f:
            f.write(data)
        files[name]=[len(data),digest(data)]
        require(p.r.sha_file(file)==files[name][1],"bad staged input")
    return files,change,ns


def load(root,name,files):
    size,sha=files[name]
    require((root/name).stat().st_size==size,"input size changed")
    raw=(root/name).read_bytes()
    require(digest(raw)==sha,"input digest changed")
    return raw


def replace(root,out,files,change,assemble):
    start=now()
    raw=load(root,"B.o",files)
    left,right=(load(root,k,files) for k in ("before","after"))
    parsed=now()
    obj=elf.Object(raw)
    indexed=now()
    data,stats=p.proposal(obj,left,right,change,lambda src:assemble(out.parent,"sample",src))
    proposed=now()
    with out.open("xb") as f:
        f.write(data)
    del obj,raw,data
    return dict(load_ns=parsed-start,index_ns=indexed-parsed,proposal_ns=proposed-indexed,
                write_release_ns=now()-proposed,trial=stats)


def rounds(root,files,change,expected,assemble,baseline):
    result=[]
    for i in range(PAIRS):
        order=["full","replace"] if i%2==0 else ["replace","full"]
        row=dict(order=order)
        with TemporaryDirectory(dir=root) as tmp:
            for method in order:
                dest=Path(tmp)/method
                dest.mkdir()
                out=dest/"sample.o"
                t0=now()
                if method=="full":
                    baseline(root/"sample.s",out)
                    parts={}
                else:
                    parts=replace(root,out,files,change,assemble)
                made=now()
                require(0<out.stat().st_size<LIMIT,"output size")
                data=out.read_bytes()
                sha=digest(data)
                require(sha==expected,"C control mismatch")
                end=now()
                row[method]=dict(ns=end-t0,produce_ns=made-t0,read_check_ns=end-made,
                                 obj=sha,bytes=len(data),**parts)
                if method==order[0]:
                    first=data
                else:
                    require(data==first,"different complete objects")
                    del first
                del data
        result.append(row)
    require(p.r.sha_file(root/"sample.s")==files["sample.s"][1],"full input changed")
    return result


def run(archive,cache,docs):
    rows=p.v.verify(cache,p.r.versions(p.v.original(archive)),docs)
    profile=docs[0]["profile"]
    p.identity(profile)
    with TemporaryDirectory(prefix="asmcache-pair-") as tmp:
        root=Path(tmp).resolve()
        files,change,base_ns=stage(root,cache,rows,p.assemble)
        pairs=rounds(root,files,change,rows["C"]["control"]["obj"],p.assemble,full)
    return dict(format=1,scripts={name:p.r.sha_file(p.HERE/name)
                for name in ("probe.py","elf.py","time_objects.py")},
                driver=profile["driver"],assembler=profile["assembler"],
                seals={k:r["seal"] for k,r in rows.items()},files=files,base_assemble_ns=base_ns,
                pairs=pairs)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("cache",type=Path)
    cli.add_argument("reports",type=Path,nargs="+")
    args=cli.parse_args()
    os.umask(0o077)
    try:
        result=run(args.archive,args.cache,[json.loads(f.read_bytes()) for f in args.reports])
    except (ValueError,OSError,KeyError,TypeError,IndexError,SubprocessError) as exc:
        cli.exit(2,f"object comparison refused: {exc}\n")
    print(p.s.canonical(result).decode(),end="")
