#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run a prebuilt header-sharing image in the actual 12-file CMake test."""
from argparse import ArgumentParser,Namespace
from contextlib import contextmanager
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from stage_headers import LAUNCH,CLIENT,sha,assemble,need,LIB
from assemble import HERE,NEXT
sys.path.insert(0,str(NEXT/"experiments/qtguards"))
import bench_guards as b
from bench_guards import base,compiler,digest,edits,REFERENCE,save

SIDES=("plain","default","lab4","trial")
ORDERS={
    "screen":[("lab4","trial")],
    "checked":[("checked",)],
    "balanced":[tuple(SIDES[(i+j)%4] for j in (0,1,3,2)) for i in range(4)]
}
original=edits.builder


@contextmanager
def switch(root,folder,side,record,interactive_command=None):
    if side in ("trial","checked"):
        interactive_command=[*interactive_command,"--guards"]
    with original(root,folder,side,record,interactive_command=interactive_command) as step:
        yield step


def scripts():
    return dict(b.scripts(),**{"time_headers.py":sha(Path(__file__)),"assemble.py":sha(HERE/"assemble.py")})


def trial(root,opt):
    runtime=assemble.hashes()
    image=opt.image
    need(sha(image/LAUNCH)==CLIENT and all(sha(image/LIB/k)==v for k,v in runtime.items()),"image inputs")
    edits.qml.ENV.update(QT_HASH_SEED="0",LC_ALL="C.UTF-8")
    plain=base.baseline(root,opt.plain)
    engines=dict(plain=plain,reference=REFERENCE,lab4=opt.release/LIB/"nested",trial=image/LIB/"guarded")
    ids={k:compiler(t) for k,t in engines.items()}
    need(len({x["cc1plus"] for x in ids.values()})==4,"compiler controls")
    doc=dict(format=1,jobs=2,mode=opt.mode,compiler=ids,runtime=runtime,scripts=scripts(),client=CLIENT,
             qt={},products=[],changes=[],runs=[])
    jobs=base.setup(root,Namespace(source=opt.source,private=opt.private,mode="full",profile="debug"),doc["qt"])
    flags=list(jobs[0].flags)
    need(all(list(j.flags)==flags for j in jobs),"unequal flags")
    doc["options"]=digest(b"\0".join(x.replace(str(root),"<ROOT>").encode() for x in flags))
    src=root/"inputs"
    (src/"CMakeLists.txt").write_text("cmake_minimum_required(VERSION 3.20)\n"
        "project(controls LANGUAGES CXX)\nadd_library(controls STATIC\n  "+"\n  ".join(sorted(b.qt.CPP))+"\n)\n")
    orig,changes=b.sequence(src)
    doc["changes"]=[(name,digest(raw)) for name,raw in changes]
    try:
        edits.builder=switch
        for order in ORDERS[opt.mode]:
            for side in order:
                img=image if side in ("trial","checked") else opt.release if side=="lab4" else None
                b.run_one(root,flags,plain if side=="plain" else REFERENCE,img,side,doc,orig,changes)
    finally:
        edits.builder=original
    b.show(doc["runs"])
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for key in ("release","image","source","private","plain","report"):
        p.add_argument(key,type=Path)
    p.add_argument("--mode",choices=ORDERS,required=True)
    opt=p.parse_args()
    need(not opt.report.exists(),"new output required")
    with TemporaryDirectory() as tmp:
        d=trial(Path(tmp).resolve(),opt)
    save(d,opt.report)
