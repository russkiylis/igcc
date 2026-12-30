#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Standalone GNU 16.2 check of the 49 COMDAT pairs. No project sources or snapshots."""
from argparse import ArgumentParser
from collections import Counter
from dataclasses import asdict
import gzip
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import matrix as m
from matrix import elf,p
from boundary import digest,require
from snapshot import canonical,sha

DRIVER=Path("/usr/lib/igcc/toolchains/16/bin/g++")
PROFILE=dict(format=1,version="16.2.0",target="x86_64-linux-gnu")
BASE=["-std=c++17","-nostdinc","-nostdinc++","-fPIC","-fno-verbose-asm","-frandom-seed=matrix"]
OUTCOMES=("exact","refused","mismatch")
BOUND=1<<20


def options(case):
    # Clang's address-significance switch has no GNU counterpart here.
    return [*BASE,*m.PROFILES[case.profile],*(x for x in case.options if x!="-fno-addrsig")]


def command(driver,root,args):
    env=dict(PATH="/usr/bin:/bin",LC_ALL="C",HOME="/nonexistent",TMPDIR=str(root),
             SOURCE_DATE_EPOCH="1735689600",IGCC_CACHE="0",IGCC_PIPE="0",CCACHE_DISABLE="1")
    result=subprocess.run([driver,*args],cwd=root,env=env,capture_output=True,
                          stdin=subprocess.DEVNULL,timeout=30)
    require(result.returncode==0 and not result.stderr,
            "compiler diagnostics "+result.stderr[:240].decode("utf8","replace"))
    return result.stdout


def emit(root,run,case,edited):
    (root/"sample.cpp").write_bytes(m.source(case,edited))
    flags=[*options(case),f"-ffile-prefix-map={root}=."]
    for args,path in (([*flags,"-S","sample.cpp"],"sample.s"),
                      ([*flags,"-c","sample.cpp"],"direct.o"),
                      (["-c","sample.s"],"stream.o")):
        require(not run([*args,"-o",path]),"unexpected compiler output")
    stream=(root/"sample.s").read_bytes()
    direct=elf.Object((root/"direct.o").read_bytes())
    obj=elf.Object((root/"stream.o").read_bytes())
    matches={int(match[2]):match for match in m.PATTERN.finditer(stream)}
    require(set(matches)==set(m.KEYS),"missing template definition")
    m.check_groups(obj,matches)
    m.check_groups(direct,matches)
    return stream,matches[case.key],obj,direct


def patch(base,control,old,new,change,build):
    if old==new:
        return dict(status="refused",reason="identical body")
    try:
        raw,trial=p.proposal(base,old,new,change,build)
    except ValueError as exc:
        return dict(status="refused",reason=str(exc))
    return dict(status="exact" if raw==control.raw else "mismatch",
                obj=trial["proposed_sha256"],field=trial["field_offset"],
                kind=trial["kind"],load=trial["changed_load"],loads=trial["loads"],
                differences=m.payload_changes(elf.Object(raw),control))


def pair(root,run,case):
    a,u,x,d=emit(root,run,case,False)
    b,v,y,e=emit(root,run,case,True)
    require(u[1]==v[1],"different selected function")
    left,right=u[0],v[0]
    change=dict(symbol=digest(u[1]),old=digest(left),new=digest(right))
    cache={}
    def mini(code):
        if code not in cache:
            (root/"load.s").write_bytes(code)
            require(not run(["-c","load.s","-o","load.o"]),"assembler output")
            cache[code]=(root/"load.o").read_bytes()
        return cache[code],0
    direct=patch(d,e,left,right,change,mini)
    stream=patch(x,y,left,right,change,mini)
    outside=(a[:u.start()],a[u.end():])==(b[:v.start()],b[v.end():])
    earlier=False
    if stream["status"]!="refused":
        used=[z[1] for line in a[:u.start()].splitlines() if (z:=p.LOAD.fullmatch(line))]
        used.extend(sym for sym,_ in p.loads(left)[:stream["load"]])
        earlier=all(sym in used for sym in (p.DEFAULT,p.ENABLED))
    return dict(case=asdict(case),flags=options(case),groups=x.inventory()["groups"],
                sources=[digest(m.source(case,i)) for i in (False,True)],asm=[digest(a),digest(b)],
                direct_obj=[digest(d.raw),digest(e.raw)],stream_obj=[digest(x.raw),digest(y.raw)],
                controls=[d.raw==x.raw,e.raw==y.raw],outside=outside,earlier=earlier,
                sizes=[len(x.raw),len(y.raw)],references=sum(bool(p.LOAD.fullmatch(s))
                for s in left.splitlines()),stream=stream,direct=direct)


def execute(driver):
    with TemporaryDirectory(prefix="igcc-gnu-matrix-") as temp:
        work=Path(temp).resolve()
        require(command(driver,work,["-dumpfullversion"]).strip()==PROFILE["version"].encode()
                and command(driver,work,["-dumpmachine"]).strip()==PROFILE["target"].encode(),
                "requires GNU G++ 16.2.0 x86_64-linux-gnu")
        rows=[]
        for i,case in enumerate(m.cases()):
            folder=work/str(i)
            folder.mkdir()
            try:
                rows.append(pair(folder,lambda args:command(driver,folder,args),case))
            except (ValueError,KeyError,IndexError) as exc:
                raise ValueError(f"{case.variant}/{case.profile}/{case.key} {exc}") from exc
    return dict(**PROFILE,rows=rows)


def natural(x):
    return type(x) is int and 0<x<BOUND


def verify(report):
    require(set(report)==set(PROFILE)|{"rows"} and type(report["format"]) is int
            and all(report[k]==v for k,v in PROFILE.items()),"wrong tool profile")
    rows=report["rows"]
    require(type(rows) is list and len(rows)==49,"expected all pairs")
    for case,r in zip(m.cases(),rows,strict=True):
        require(canonical(r["case"])==canonical(asdict(case)) and r["flags"]==options(case)
                and r["sources"]==[digest(m.source(case,b)) for b in (False,True)]
                and natural(r["groups"]) and r["groups"]==5,"wrong test input")
        for k in ("asm","stream_obj","direct_obj"):
            require(type(r[k]) is list and len(r[k])==2 and all(sha(v) for v in r[k]),"bad hash pair")
        require(type(r["sizes"]) is list and len(r["sizes"])==2 and all(map(natural,r["sizes"]))
                and type(r["outside"]) is type(r["earlier"]) is bool
                and type(r["references"]) is int and 0<=r["references"]<BOUND,"invalid bounds")
        agreed=[x==y for x,y in zip(r["stream_obj"],r["direct_obj"],strict=True)]
        require(canonical(r["controls"])==canonical(agreed),"control equality")
        if all(agreed):
            require(canonical(r["direct"])==canonical(r["stream"]),"inconsistent proposals")
        for k in ("stream","direct"):
            candidate=r[k]
            if candidate["status"]=="refused":
                require(set(candidate)=={"status","reason"} and type(candidate["reason"]) is str
                        and 0<len(candidate["reason"])<256,"missing refusal reason")
                if k=="stream":
                    require(not r["earlier"],"filter on refused case")
                continue
            exact=candidate["obj"]==r[k+"_obj"][1]
            require(sha(candidate["obj"]) and candidate["status"]==("exact" if exact else "mismatch")
                    and type(candidate["differences"]) is list
                    and not (exact and candidate["differences"]),"candidate status")
            field=candidate["field"]
            require(natural(field) and field%8==4 and (k!="stream" or field+4<=r["sizes"][0])
                    and natural(candidate["kind"]) and candidate["kind"] in p.PCREL
                    and natural(candidate["loads"]) and 2<=candidate["loads"]==r["references"]<=32
                    and type(candidate["load"]) is int and 0<=candidate["load"]<r["references"],
                    "unsupported candidate")
    return rows


def summary(rows):
    def count(items,key="stream"):
        counts=Counter(r[key]["status"] for r in items)
        return "/".join(str(counts[label]) for label in OUTCOMES)
    agreed=[r for r in rows if all(r["controls"])]
    outer=[r for r in agreed if r["outside"]]
    strict=[r for r in outer if r["earlier"]]
    print("GNU 16.2 x86-64, exact/refused/mismatch. Stream",count(rows),"direct",count(rows,"direct"))
    print("Equal controls",count(agreed),"unchanged outside",count(outer),"prior loads too",count(strict))
    print(" ".join(key+"="+count(r for r in rows if r["case"]["profile"]==key) for key in m.PROFILES))
    misses=Counter(r["case"]["variant"] for r in rows if r["stream"]["status"]=="mismatch")
    print("Mismatches",",".join(f"{name}={n}" for name,n in sorted(misses.items())) or "none")


def main():
    cli=ArgumentParser(description=__doc__)
    mode=cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run",type=Path,metavar="NEW.json.gz",
                      help="compile all pairs, save the report and .sha256, then reopen and verify")
    mode.add_argument("--check",type=Path,metavar="LOCAL.json.gz",
                      help="check the local report and its adjacent .sha256 without a compiler")
    cli.add_argument("--driver",type=Path,default=DRIVER,help=f"default: {DRIVER}")
    args=cli.parse_args()
    path=args.run or args.check
    pin=Path(str(path)+".sha256")
    os.umask(0o077)
    try:
        if args.run:
            require(path.parent.is_dir() and not path.exists() and not pin.exists(),"need unused paths")
            report=execute(args.driver)
            verify(report)
            raw=canonical(report)
            require(len(raw)<BOUND,"report too large")
            with path.open("xb") as out:
                out.write(gzip.compress(raw,mtime=0))
            with pin.open("x",encoding="ascii") as out:
                out.write(digest(raw)+"\n")
        with gzip.open(path,"rb") as src:
            raw=src.read(BOUND)
        require(len(raw)<BOUND and digest(raw)==pin.read_text(encoding="ascii").strip(),"report digest")
        report=json.loads(raw)
        require(raw==canonical(report),"noncanonical JSON")
        summary(verify(report))
    except (ValueError,OSError,RuntimeError,TypeError,IndexError,KeyError,EOFError,
            subprocess.SubprocessError,OverflowError,RecursionError) as exc:
        cli.exit(2,f"GNU matrix refused: {exc}\n")


if __name__=="__main__":
    main()
