#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Independently verify the dual preprocessor, runtime, mixed program and Qt archive."""
from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import merge
import time_headers as timing
import verify_mixed
import verify_qtguards as guards
from time_headers import CLIENT,LIB,HERE,NEXT,assemble,sha,need
from verify_plain import read,sha as pin

RESULTS=HERE/"results"
UNITS={
    "files.cc":"538dbab9349fb00870c665b9aa8a18048726146136b9009036f8a3648b2b1e5d",
    "lex.cc":"c9a4a1d17430ca3b8db2c62f737ba41a9a60ceb37cf342b6a03f10869721c095",
    "symtab.cc":"d06def409fceffe51d2fc97bc6802dad5c5ecf6723e819f9031870e47d1f6779",
    "directives.cc":"6069d93b498f860ad7b353eb07117655886bfc9d927e8bc83385300bb974cc0d",
}
SCRIPTS=("assemble.py","build","merge.py","stage_headers.py","change_paths.py",
         "../experiments/notices/notice.inc","../experiments/notices/define.inc","../experiments/notices/generate.py",
         "../experiments/guarded/guards.inc","../experiments/guarded/conditional.inc",
         "../experiments/guarded/guarded-cut.inc","../experiments/guarded/symbols.inc")


def scripts():
    return {k:sha(HERE/k) for k in SCRIPTS}


def inputs(source,fast):
    with TemporaryDirectory() as d:
        combined=Path(d)
        data=(fast/"files.cc").read_bytes()
        (combined/"lab2.input").write_bytes(data)
        (combined/"files.cc").write_bytes(merge.rebase.history.generate(data,"resolved"))
        (combined/"lex.cc").write_bytes((fast/"lex.cc").read_bytes())
        units=merge.generate(source,combined)
        need({k+".cc":merge.digest(v) for k,v in units.items()}==UNITS,"libcpp sources")


def image_pins(image,controls):
    release=json.loads((NEXT/"debug/results/identity.json").read_bytes())
    need(image["client"]==controls["client"]==release["client"]==CLIENT
         and image["profile"]==controls["profile"]==release["editor_fdata"]
         and image["format"]==1 and image["version"]=="igcc-lab "+assemble.VERSION
         and image["runtime"]==assemble.hashes() and pin(image["compiler"])
         and image["compiler"] not in (*controls["compiler"].values(),image["native"]),"unexpected runtime")
    f=image["files"]
    need(set(f)==set(UNITS)|{"cc1plus","libcpp.a","incpath.o","parser.o","cp-gimplify.o"}
         and all(map(pin,f.values())) and all(f[k]==v for k,v in UNITS.items()) and
         f["cc1plus"]==image["native"]!=release["before_bolt"],"compiler build inputs")
    need(controls["compiler"]["plain"]==guards.base.PLAIN and
         controls["compiler"]["lab4"]==release["cc1plus"] and
         controls["compiler"]["reference"]==release["reference"],"unexpected controls")
    return dict(runtime=image["runtime"],client=CLIENT,options=controls["options"],
                compiler={**controls["compiler"],"trial":image["compiler"]})


def verify(source=None,fast=None):
    meta=json.loads((RESULTS/"identity.json").read_bytes())
    controls=json.loads((NEXT/"experiments/qtguards/results/identity.json").read_bytes())
    groups={"templates-"+k for k in timing.ORDERS}|{"mixed-screen","mixed-full","changes"}
    need(meta["format"]==1 and meta["scripts"]==scripts() and
         set(meta["reports"])==groups=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"report set")
    image=meta["image"]
    ids=image_pins(image,controls)
    need(bool(source)==bool(fast),"use both --source and --fast")
    if source:
        inputs(source,fast)
    for v in ("screen","full"):
        verify_mixed.validate(read(RESULTS,"mixed-"+v,meta),image,v=="full")
    guards.check_changes(read(RESULTS,"changes",meta),ids,release=assemble.VERSION)
    for mode in timing.ORDERS:
        d=read(RESULTS,"templates-"+mode,meta)
        guards.validate(d,mode,ids,controls["changes"],runner=timing,release=assemble.VERSION)


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path)
    p.add_argument("--fast",type=Path)
    args=p.parse_args()
    verify(args.source,args.fast)
