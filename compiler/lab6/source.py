#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage the checked-in C++ directly or compare it with the lab6 release recipe."""
from argparse import ArgumentParser
from difflib import unified_diff
import gzip
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
ANGLE=ROOT/"next/experiments/angle"
sys.path.insert(0,str(ANGLE))
import angle_build as a
from angle_build import need


def copy_sources(out):
    """The common makefile expects nine units in a directory called lab5."""
    out.mkdir(mode=0o700)
    targets=[Path(p) for p in a.SUPPORT]
    native=HERE.parent/"lab5"
    units=sorted(p.relative_to(ROOT) for p in native.rglob("*.cc"))
    need(len(units)==9 and Path(a.LEX) in units,"compiler source list")
    targets+=units
    for line in (ROOT/"next/patches/after.sha256").read_text().splitlines():
        _,name=line.split()
        targets.append(Path("compiler/exp2")/name)
    for target in targets:
        need(not target.is_absolute() and ".." not in target.parts,"unsafe source manifest")
        src=HERE/"libcpp/lex.cc" if target==Path(a.LEX) else ROOT/target
        need(src.is_file() and not src.is_symlink(),"source file")
        (out/target).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,out/target)


def files(tree):
    return {p.relative_to(tree):a.digest(p.read_bytes()) for p in tree.rglob("*") if p.is_file()}


def check():
    before=(ROOT/a.LEX).read_bytes()
    after=(HERE/"libcpp/lex.cc").read_bytes()
    patch="".join(unified_diff(before.decode().splitlines(True),after.decode().splitlines(True),
                               "a/libcpp/lex.cc","b/libcpp/lex.cc"))
    need(patch.encode()==(HERE/"lex.patch").read_bytes(),"stale source diff")
    trial=json.load(gzip.open(ANGLE/"results/first.json.gz"))
    need(a.digest(after)==trial["lexical"],"different trial lexer")
    with TemporaryDirectory() as tmp:
        src=Path(tmp)/"src"
        ref=Path(tmp)/"ref"
        copy_sources(src)
        a.stage(ref)
        need(files(src)==files(ref),"release and direct build inputs differ")
    print("Lab6 complete lexer, diff and all staged C++ units match the package recipe.")


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--stage",type=Path,help="copy local C++ changes to a new build tree without rewriting")
    args=cli.parse_args()
    if args.stage:
        copy_sources(args.stage)
    else:
        check()
