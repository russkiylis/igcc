#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure queued versus concurrent typed validation, including both ordinary compilers."""
from argparse import ArgumentParser
from pathlib import Path
from shlex import quote
import shutil
from statistics import median
from tempfile import TemporaryDirectory
from time import monotonic_ns

from overlap import Concurrent,TOOL,require
from predict import HERE
import time_splice as splice
from time_splice import digest,obs,compiler,edit,prefixes,save,ordinary_assembly

GNU="23ee99bd47606689a0737c70b8a590d880ac1ce1cdb1af6da93821515998b331"
SIDES=("gnu","exp2","serial","concurrent")
FILES=("time_pair.py","overlap.py","predict.py")


def scripts():
    return {**{k:digest((HERE/k).read_bytes()) for k in FILES},"splice":splice.scripts()}


def baseline(root,plain):
    dest=root/"control"
    dest.mkdir()
    cc=dest/"cc1plus"
    shutil.copy2(plain/"cc1plus",cc)
    require(digest(cc.read_bytes())==GNU,"GCC 16.2 control")
    binary=dest/"cxx"
    binary.write_text(f'#!/bin/sh\nexec {TOOL} -B{quote(str(dest)+"/")} "$@"\n')
    binary.chmod(0o700)
    require(compiler(binary)["cc1plus"]==GNU,"driver")
    for flag in ("-print-prog-name=as","-print-file-name=libstdc++.so","-print-prog-name=ld"):
        args=[obs.run([t,flag],root) for t in (binary,TOOL)]
        require(all(not p.returncode and not p.stderr for p in args) and
                args[0].stdout==args[1].stdout,"unexpected auxiliary tools")
    return binary


def order(i):
    return [SIDES[(i+j)%4] for j in (0,1,3,2)]


def measure(session,gnu,source,sides,check):
    j=session.job
    row=dict(order=list(sides),source=digest(source))
    results={}
    for name in sides:
        j.write(source)
        if name in ("gnu","exp2"):
            result=j.direct(gnu if name=="gnu" else TOOL).success()
            stats=dict(ns=result.elapsed)
        else:
            if name=="retain":
                result,stats=session.initial()
            elif name=="serial":
                result,stats=session.rebuild(source)
            elif name=="concurrent":
                result,stats=session.overlap(source)
            else:
                raise ValueError("unexpected side")
            # No acceptance on the basis of the semantic probe alone.
            # At all speeds compare actual object bytes with both controls.
            if check:
                stats["assembly"]=ordinary_assembly(session,j.asm)
        print(name,round(stats["ns"]/1e9,4),round(stats.get("overlap_ns",0)/1e9,4),flush=True)
        require(not result.diagnostics,"unexpected warning")
        results[name]=result
        row[name]=dict(**stats,output=result.signatures())
    for v in results.values():
        v.check(results["exp2"])
    return row


def summary(rows):
    times={k:median(r[k]["ns"] for r in rows)/1e9 for k in SIDES}
    print("median",*(f"{k} {v:.4f}" for k,v in times.items()))
    for k in SIDES[:-1]:
        speed=median(r[k]["ns"]/r["concurrent"]["ns"] for r in rows)
        print("vs",k,f"{speed:.3f}x")
    print("concurrent ms",*(f"{k} {median(r['concurrent'][k] for r in rows)/1e6:.2f}"
          for k in ("plan_ns","parse_ns","worker_ns","join_ns","assembly_ns","overlap_ns")))


def trial(root,archive,plain,full):
    gnu=baseline(root,plain)
    binary=obs.plugin(root,"splice.cc")
    j,meta=obs.job(root,archive)
    original=j.source.read_bytes()
    require(digest(original)==splice.SOURCE,"unknown input")
    doc=dict(format=1,full=full,compiler=compiler(TOOL),gnu=compiler(gnu),archive=prefixes.ARCHIVE_SHA,
             options=meta["options"],plugin=digest(binary.read_bytes()),scripts=scripts(),
             concurrent_jobs=2,serial_jobs=1,pch=False,rounds=[])
    session=Concurrent(root,j,binary,original)
    try:
        doc["base"]=measure(session,gnu,original,("gnu","exp2","retain"),True)
        both=edit(edit(original,"loop"),"value")
        for i in range(4 if full else 1):
            doc["rounds"].append(measure(session,gnu,both,order(i),i==0))
        start=monotonic_ns()
        session.parent.close()
        doc["close_ns"]=monotonic_ns()-start
    except BaseException:
        session.parent.close(force=True)
        raise
    summary(doc["rounds"])
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("plain",type=Path)
    p.add_argument("report",type=Path)
    p.add_argument("--full",action="store_true")
    o=p.parse_args()
    require(not o.report.exists(),"new output required")
    with TemporaryDirectory() as d:
        data=trial(Path(d).resolve(),o.archive.absolute(),o.plain.resolve(),o.full)
    save(o.report,data)
