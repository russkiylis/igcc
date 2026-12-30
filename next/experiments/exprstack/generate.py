#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Create a private GCC 16.2 C++ parser with lazy binary expression slots."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import difflib

PIN = "ceafcd2ad836728eff4861eae016710dfefe8d83ec6539c47309d9b22871eb7e"
UNIT = "gcc/cp/parser.cc"
SLOT = """/* Each push starts the lifetime of a complete entry.  No entry is
   needed before the first operator of increasing precedence.  */
union cp_parser_expression_slot
{
  cp_parser_expression_stack_entry item;
  cp_parser_expression_slot () {}
};
static_assert (std::is_trivially_copyable<cp_parser_expression_stack_entry>::value,
               "the stack requires simple copies");
static_assert (std::is_trivially_destructible<cp_parser_expression_stack_entry>::value,
               "stack pops do not destroy entries");

"""
CHANGES = [
    ("/* The stack for storing partial expressions.", SLOT + "/* The stack for storing partial expressions."),
    ("typedef struct cp_parser_expression_stack_entry\n", "typedef union cp_parser_expression_slot\n"),
    ("cp_parser_expression_stack_entry *sp =", "cp_parser_expression_slot *sp ="),
    ("cp_parser_expression_stack_entry *disable_warnings_sp =", "cp_parser_expression_slot *disable_warnings_sp ="),
    ("\t  *sp = current;", "\t  ::new (&sp->item) cp_parser_expression_stack_entry (current);"),
    ("\t  current = *sp;", "\t  current = sp->item;"),
]


def render(data, baseline=False):
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected pristine GNU GCC 16.2 gcc/cp/parser.cc")
    source = data.decode()
    if not baseline:
        for before, after in CHANGES:
            if source.count(before) != 1:
                raise ValueError(f"expected one parser anchor {before!r}")
            source = source.replace(before, after)
    return source


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--base", action="store_true")
    cli.add_argument("--diff", action="store_true")
    args = cli.parse_args()
    data = (args.source/UNIT).read_bytes()
    result = render(data, args.base)
    if args.diff:
        result = "".join(difflib.unified_diff(data.decode().splitlines(True), result.splitlines(True),
                                              "a/"+UNIT, "b/"+UNIT))
    else:
        # Preserve builtin source locations and the name used for PGO.
        if not args.base:
            anchor = CHANGES[0][0]
            line = data.decode().split(anchor)[0].count("\n") + 1
            result = result.replace(anchor, f"#line {line}\n"+anchor)
        result = f'#line 1 "{args.source/UNIT}"\n'+result
    with args.output.open("xb") as f:
        f.write(result.encode())
