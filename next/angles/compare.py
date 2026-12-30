#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time both released entry points and two independent compiler controls on one host."""
from argparse import ArgumentParser
import gzip
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import installed as inst
from installed import run, CXX, ENGINE, LAUNCH, edits, idle, digest, need, lab

SIDES=("gnu","exp2","lab5","lab6")
ORDERS={
    "screen":[("lab5","lab6")],
    "balanced":[tuple(SIDES[(i+j)%4] for j in (0,1,3,2)) for i in range(4)],
    "check":[("lab6",)],
    "trim":[("lab6","trim"),("trim","lab6")],
}


def host():
    flags=Path("/proc/cpuinfo").read_text().split("flags",1)[1].splitlines()[0].split()
    return dict(cpu=Path("/proc/cpuinfo").read_text().split("model name",1)[1].splitlines()[0].split(":")[1].strip(),
                affinity=len(os.sched_getaffinity(0)),features=[k for k in ("sse2","sse4_2","avx","avx2") if k in flags])


def record(root,o):
    run.qml.ENV.update(QT_HASH_SEED="0",LC_ALL="C.UTF-8")
    lib=o.unpacked/"usr/lib/igcc-lab"
    versions={}
    for name,base in (("lab5",ENGINE),("lab6",lib)):
        versions[name]=run.call(root,["/usr/bin/python3","-IB",base/"entry.py","--version"]).decode().strip()
    need(versions=={"lab5":"igcc-lab "+lab.BASE.VERSION,"lab6":"igcc-lab "+lab.VERSION},"wrong CLI")
    need(LAUNCH.read_bytes()==(o.unpacked/"usr/bin/igcc-lab-launch").read_bytes(),"different launcher")
    source=root/"inputs"
    folder=root/"build"
    tools={"gnu":run.qml.baseline(root,o.plain),"exp2":CXX,"lab5":ENGINE/"nested","lab6":lib/"nested"}
    controls={s:run.qml.compiler(f) for s,f in tools.items()}
    runtime={s:{p.name:digest(p.read_bytes()) for p in folder.iterdir() if p.is_file()}
             for s,folder in (("lab5",ENGINE),("lab6",lib))}
    need(len({r["cc1plus"] for r in controls.values()})==4,"compiler controls")
    doc=dict(format=1,mode=o.mode,host=host(),jobs=2,versions=versions,compiler=controls,runtime=runtime,
             script=digest(Path(__file__).read_bytes()),inputs=run.scripts(),launcher=digest(LAUNCH.read_bytes()),
             sources=run.src.extract(o.archive,source),runs=[],products=[])
    clean,changes=run.src.modifications(source)
    doc["changes"]=[[k,digest(raw)] for k,raw in changes]
    for order in ORDERS[o.mode]:
        for side in order:
            for name,raw in clean.items():
                (source/"commands"/name).write_bytes(raw)
            live=side in ("lab5","lab6","trim")
            files,opts=run.configure(folder,source,o.private,CXX if live else tools[side],o.mode!="screen",live)
            need(doc.setdefault("options",opts)==opts,"different C++ flags")
            route=["/usr/bin/python3","-IB",(ENGINE if side=="lab5" else lib)/"entry.py","edit",folder,"--overlap"]
            if side in ("lab6","trim"):
                route.append("--angles")
            if side=="trim":
                route.append("--trim")
            row=dict(side=side,steps=[])
            how=("checked" if o.mode=="check" else "live") if live else "default"
            log=folder/".ninja_log"
            last=log.read_bytes() if log.exists() else b""
            with edits.builder(root,folder,how,row,interactive_command=route if live else None) as step:
                for i,(name,blob) in enumerate([("",b""),*changes]):
                    if i:
                        (source/"commands"/name).write_bytes(blob)
                    elapsed=step()
                    mem=idle()
                    now=log.read_bytes()
                    edges=run.edges(edits.recent(last,now),files,name)
                    last=now
                    product=run.snapshot(folder,files,i)
                    if not doc["runs"]:
                        if i:
                            run.delta(doc["products"][i-1],product,name)
                        doc["products"].append(product)
                    need(product==doc["products"][i],("object, dependency or link differs",side,i))
                    row["steps"].append(dict(ns=elapsed,idle=mem,edges=edges,products=edits.fingerprint(product)))
            need(not idle()["count"],"resident parser")
            if live:
                need(all(not t["status"] and "mismatch" not in t["results"] for t in row["report"]["steps"]),
                     "live session mismatch")
            print(side,*[round(n/1e9,3) for n in run.totals(row)],
                  [s["served"] for s in row.get("report",{}).get("steps",[])],flush=True)
            doc["runs"].append(row)
            shutil.rmtree(folder)
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for k in ("archive","unpacked","plain","private","out"):
        p.add_argument(k,type=Path)
    p.add_argument("--mode",choices=ORDERS,required=True)
    o=p.parse_args()
    need(not o.out.exists(),"new result")
    with TemporaryDirectory() as temp:
        data=record(Path(temp).resolve(),o)
    with o.out.open("xb") as stream:
        stream.write(gzip.compress(json.dumps(data,sort_keys=True,separators=(",",":")).encode(),mtime=0))
