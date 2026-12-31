#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Avoid redispatch of INTEGER_CST to int_const_convert in GCC 16.2."""
from argparse import ArgumentParser
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path

UNIT = "gcc/fold-const.cc"
PIN = "cb432059353fdc19e32f1f0ff5a6230f9a6ce41ea41af621791e1a1fc47cc506"
BEFORE = """    case OFFSET_TYPE: case BITINT_TYPE:
      if (TREE_CODE (arg) == INTEGER_CST)
\t{
\t  tem = fold_convert_const (NOP_EXPR, type, arg);
\t  if (tem != NULL_TREE)
\t    return tem;
\t}
"""
AFTER = """    case OFFSET_TYPE: case BITINT_TYPE:
      if (TREE_CODE (arg) == INTEGER_CST)
\t{
\t  tem = int_const_convert (type, arg, !POINTER_TYPE_P (orig));
\t  if (tem != NULL_TREE)
\t    return tem;
\t}
"""


def render(data, baseline=False):
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected pristine GNU GCC 16.2 " + UNIT)
    source = data.decode()
    if source.count(BEFORE) != 1:
        raise ValueError("unexpected conversion branch")
    return source if baseline else source.replace(BEFORE, AFTER)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--base", action="store_true")
    cli.add_argument("--diff", action="store_true")
    args = cli.parse_args()
    path = args.source / UNIT
    data = path.read_bytes()
    text = render(data, args.base)
    if args.diff:
        text = "".join(unified_diff(data.decode().splitlines(True), text.splitlines(True),
                                    "a/" + UNIT, "b/" + UNIT))
    else:
        text = f'#line 1 "{path}"\n' + text
    with args.output.open("xb") as f:
        f.write(text.encode())
