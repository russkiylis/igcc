#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Add a separate guarded-header path to the exact lab4 preprocessor."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec,spec_from_file_location
from pathlib import Path

HERE=Path(__file__).resolve().parent
EXPERIMENTS=HERE.parent/"experiments"


def module(name):
    spec=spec_from_file_location(name.replace("/", "_"),EXPERIMENTS/(name+".py"))
    unit=module_from_spec(spec)
    spec.loader.exec_module(unit)
    return unit


rebase=module("qtguards/rebase")
notices=module("notices/generate")
prepare=rebase.prepare
change=prepare.update
BASE=prepare.PINS
TRACKER="0225fcfb6172e42fad3bc19eab01e3b8cdf510c85f61b3ab1e2c5be7b4518877"


def digest(data):
    return sha256(data).hexdigest()


def extract(code,first,last):
    if code.count(first)!=1 or code.count(last)!=1:
        raise ValueError("missing reviewed range")
    start=code.index(first)
    return code[start:code.index(last,start)]


def lexer(original):
    source=original.decode()
    if digest(original)!=BASE["lex"]:
        raise ValueError("unexpected lexer")
    # Preserve lab4's pragma-once boundary and byte-exact outer check.
    original_inner=extract(source,"static bool\nigcc_inner (cpp_buffer *b)\n","size_t\nigcc_inner_size ()\n")
    original_pair=extract(source,"// The sole difference permitted in the outer prefix",
                          "static bool\nigcc_at_boundary (")
    updated=notices.generate(prepare.lexer(source).encode()).decode()
    updated=change(updated,"bool igcc_inside_header;",
                   "bool igcc_inside_header;\nbool igcc_inside_guard;")
    updated=change(updated,'  if (inner && strcmp (inner, "1"))',
                   '  igcc_inside_guard = inner && !strcmp (inner, "2");\n'
                   '  if (inner && !igcc_inside_guard && strcmp (inner, "1"))')
    updated=change(updated,"static bool\nigcc_inner (cpp_reader *r, cpp_buffer *b)\n",
                   original_inner+"static bool\nigcc_guard_inner (cpp_reader *r, cpp_buffer *b)\n")
    updated=change(updated,"? !igcc_inner (r, b)",
                   "? !(igcc_inside_guard ? igcc_guard_inner (r, b) : igcc_inner (b))")
    updated=change(updated,"(!igcc_inside_header && b->if_stack)","(!igcc_inside_guard && b->if_stack)")
    updated=change(updated,"igcc_check_pair (cpp_reader *r,", "igcc_guard_pair (cpp_reader *r,")
    boundary="static bool\nigcc_at_boundary ("
    updated=change(updated,boundary,original_pair+boundary)
    updated=change(updated,"outer = igcc_check_pair (r, src.data, src.len);",
                   "outer = (igcc_inside_guard ? igcc_guard_pair : igcc_check_pair)\n"
                   "                  (r, src.data, src.len);")
    # Subsequent promotion returns to the usual main-file boundary rules.
    updated=change(updated,"  igcc_inside_header = false;",
                   "  igcc_inside_guard = false;\n  igcc_inside_header = false;")
    return updated.encode()


def files(original,current):
    first=prepare.files(original.decode()).encode()
    guarded=rebase.rebuild(original,current,first)
    if digest(guarded)!=TRACKER:
        raise ValueError("unexpected file tracker")
    normal=current.decode()
    start="static bool\nigcc_private_header ("
    after="extern bool igcc_rename_dep ("
    old=extract(normal,start,after)
    modified=extract(guarded.decode(),start,after)
    if not modified.startswith(start):
        raise ValueError("missing switch code")
    modified=change(modified,start,"static bool\nigcc_guard_header (")
    # Keep the existing function and select one before changing any state.
    select="""extern bool igcc_inside_guard;
extern size_t igcc_switch_guard (cpp_reader *, const uchar *, size_t);

"""
    normal=change(normal,old,old+select+modified)
    normal=change(normal,"!igcc_private_header (r, from, to)",
                  "!(igcc_inside_guard ? igcc_guard_header : igcc_private_header)\n"
                  "          (r, from, to)")
    return normal.encode()


def generate(root,combined):
    raw={k:((root/"libcpp"/(k+".cc")) if k not in ("files","lex")
            else combined/("lab2.input" if k=="files" else "lex.cc")).read_bytes() for k in BASE}
    if {k:digest(v) for k,v in raw.items()}!=BASE:
        raise ValueError("expected GCC 16.2 and lab4 libcpp inputs")
    return dict(files=files(raw["files"],(combined/"files.cc").read_bytes()),
                lex=lexer(raw["lex"]),symtab=prepare.symbols(raw["symtab"].decode()).encode(),
                directives=raw["directives"]+b"\n"+prepare.part("conditional").encode())


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for k in ("source","combined","output"):
        cli.add_argument(k,type=Path)
    opt=cli.parse_args()
    for k,data in generate(opt.source,opt.combined).items():
        with (opt.output/(k+".cc")).open("xb") as target:
            target.write(data)
