#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Profile an unmodified compiler on the Unix QmlPuppetCommunication sources."""
from argparse import ArgumentParser
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json
from platform import machine, system
from random import Random
import re

spec = spec_from_file_location("exprhelpers",Path(__file__).resolve().parents[1]/"exprstack/compare.py")
cc = module_from_spec(spec)
spec.loader.exec_module(cc)
PIN = "add269d96f9ec936d626ce695fd2314f85b5e2c53088d938c5ed59458ed4f392"


def inventory(root):
    cmake = root/"QmlPuppetCommunication.cmake"
    if cc.digest(cmake) != PIN:
        raise ValueError("expected the pinned QmlPuppetCommunication source manifest")
    result = []
    for block in cmake.read_bytes().split(b"extend_qtc_library(")[1:]:
        prefix = re.search(rb"SOURCES_PREFIX \$\{CMAKE_CURRENT_LIST_DIR\}/([a-z]+)",block)
        if not prefix or b"CONDITION NOT UNIX" in block:
            continue
        for source in re.findall(rb"\b(\w+\.cpp)\b",block):
            result.append(prefix[1].decode()+"/"+source.decode())
    if len(result) != 46 or len(set(result)) != 46 or "container/sharedmemory_unix.cpp" not in result:
        raise ValueError("unexpected Unix source list")
    return sorted(result)


def main():
    cli = ArgumentParser(description=__doc__)
    for n in ("image","source","work"):
        cli.add_argument(n,type=Path)
    cli.add_argument("--sysroot",type=Path,default=Path("/"))
    cli.add_argument("--private",type=Path)
    cli.add_argument("--mkspec",type=Path)
    cli.add_argument("--seed",type=int,default=162053)
    cli.add_argument("--reverse",action="store_true")
    a=cli.parse_args()
    image,src,work=a.image.resolve(strict=True),a.source.resolve(strict=True),a.work.resolve()
    includes=cc.options(a.sysroot.resolve(),src,a.private.resolve() if a.private else None)
    paths=inventory(src)
    Random(a.seed).shuffle(paths)
    if a.reverse:
        paths.reverse()
    work.mkdir(mode=0o700)
    (work/"tmp").mkdir(mode=0o700)
    data=dict(host=[system(),machine()],image=cc.digest(image),cmake=PIN,seed=a.seed,reverse=a.reverse,cases={},omitted={})
    for i,rel in enumerate(paths):
        path=src/rel
        before=cc.digest(path)
        flags=includes
        if rel=="container/sharedmemory_unix.cpp":
            platform=a.mkspec or a.sysroot/"usr/lib/x86_64-linux-gnu/qt6/mkspecs/linux-g++"
            if not (platform/"qplatformdefs.h").is_file():
                data["omitted"][rel]="missing Linux qplatformdefs.h"
                continue
            flags=flags+["-I"+str(platform.resolve())]
        timing,products=cc.compile_one(image,path,flags,work,True)
        if before != cc.digest(path):
            raise ValueError("source changed")
        asm=(work/"probe.s").read_bytes()
        dep=(work/"probe.d").read_bytes().replace(b"\\\n",b" ")
        data["cases"][rel]=dict(input=before,timing=timing,products=products,assembly_bytes=len(asm),
                               dependencies=len(dep.split())-1)
        print(i+1,rel,round(timing[1]/1e6),len(asm),flush=True)
    if cc.digest(image)!=data["image"]:
        raise ValueError("compiler changed")
    (work/"report.json").write_text(json.dumps(data,indent=2)+"\n")


if __name__=="__main__":
    main()
