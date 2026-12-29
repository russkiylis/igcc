#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Try a direct-mapped positive lookup during an ordinary GCC 16.2 mark, in a separate build."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

PIN="2399e808a15540137bfc85ea25084a18c7f035f25c39de7126c3688ddea3948f"
HERE=Path(__file__).resolve().parent


def generate(data):
    if sha256(data).hexdigest()!=PIN:
        raise ValueError("unexpected igcc 16.2 allocator")
    text=data.decode()
    a="bool\nggc_set_mark (const void *p)\n{"
    b="  clear_marks ();\n  ggc_mark_roots ();\n  ggc_handle_finalizers ();"
    if text.count(a)!=1 or text.count(b)!=1:
        raise ValueError("unexpected GC phase or mark hook")
    text=text.replace(a,(HERE/"table.inc").read_text()+"\n"+a+"""
  if (igcc_recently_marked (p))
    return true;
""")
    return text.replace(b,b.replace("ggc_mark_roots","igcc_mark_roots")).encode()


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("input",type=Path)
    cli.add_argument("out",type=Path)
    opt=cli.parse_args()
    buf=generate(opt.input.read_bytes())
    with opt.out.open("xb") as out:
        out.write(buf)
