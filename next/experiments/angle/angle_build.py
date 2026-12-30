#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build against the published native files without modifying the lab5 baseline."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import shutil
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE.parents[1]/"headers"))
import assemble
from assemble import need

HEADER=ROOT/"compiler/experimental/angle.h"
LEX="compiler/lab5/libcpp/lex.cc"
INPUT="c9a4a1d17430ca3b8db2c62f737ba41a9a60ceb37cf342b6a03f10869721c095"
CONTROL="cb4eec0762e6b9f7f6248cd3901fd49666dd814f3e26fd5853c2a42de1e1382b"
PROFILE="ae91fdf4d5b9719b063e149c9868bf8119ad6addb646af203bffc5dff36152f9"
SUPPORT=("compiler/compile","compiler/native.mk","next/patches/after.sha256",
         "next/experiments/dwarf/dwarf.mk","next/experiments/guarded/guarded.mk")
COMPONENT=rb"[A-Za-z0-9_][A-Za-z_0-9.-]*"
ANGLE=rb"<(?![^>\n]*\.\.)"+COMPONENT+rb"(?:/"+COMPONENT+rb")*>"


def digest(raw):
    return sha256(raw).hexdigest()


def changed(raw):
    need(digest(raw)==INPUT,"different lab5 lexer")
    func=b"static bool\nigcc_inner (cpp_buffer *b)\n"
    point=b"  pos = igcc_skip_banners (s, pos + sizeof (once) - 1, n);\n"
    need(raw.count(func)==raw.count(point)==1 and raw.index(func)<raw.index(point),"inner boundary")
    fast=b"""  if (igcc_angle_include (s + pos, n - pos))
    {
      igcc_nested_cut = n;
      return true;
    }
"""
    return raw.replace(func,HEADER.read_bytes()+b"\n"+func).replace(point,point+fast)


def plan(raw):
    need(digest(raw)==CONTROL,"different grouping policy")
    line,=[s for s in raw.splitlines() if s.startswith(b"INNER = ")]
    new=(b"INNER = re.compile(BANNER + rb'#pragma once\\n' + BANNER + rb'#include "
         b"(?:\"(' + LEAF + rb')\"|' + "+repr(ANGLE).encode()+b" + rb')\\n')")
    return raw.replace(line,new)


def stage(out):
    out.mkdir(mode=0o700)
    for path in SUPPORT:
        file=out/path
        file.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/path,file)
    for p in sorted((ROOT/"compiler/lab5").rglob("*.cc")):
        need(p.is_file() and not p.is_symlink(),"native unit")
        dst=out/p.relative_to(ROOT)
        dst.parent.mkdir(parents=True,exist_ok=True)
        dst.write_bytes(changed(p.read_bytes()) if dst==out/LEX else p.read_bytes())
    # Verify the base units separately before compiling the extension.
    for row in (ROOT/"next/patches/after.sha256").read_text().splitlines():
        h,name=row.split()
        need(".." not in Path(name).parts and not Path(name).is_absolute(),"manifest path")
        rel=Path("compiler/exp2")/name
        need(digest((ROOT/rel).read_bytes())==h,"base source")
        (out/rel).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/rel,out/rel)
    need(digest((out/LEX).read_bytes())==digest(changed((ROOT/LEX).read_bytes())),"missing lexer")


def runtime(folder,tool):
    assemble.render(folder)
    p=folder/"plan.py"
    p.write_bytes(plan(p.read_bytes()))
    shutil.copyfile(tool,folder/"cc1plus")
    (folder/"cc1plus").chmod(0o700)
    return {f.name:digest(f.read_bytes()) for f in folder.iterdir() if f.is_file()}


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    args=p.parse_args()
    stage(args.out)
