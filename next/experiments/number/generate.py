#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Try the expression alternative first for numeric C++17+ template arguments."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

PIN = "ceafcd2ad836728eff4861eae016710dfefe8d83ec6539c47309d9b22871eb7e"
ANCHOR = "  /* There's really no way to know what we're looking at, so we just"
FAST = """  if (cxx_dialect > cxx14
      && cp_lexer_next_token_is (parser->lexer, CPP_NUMBER))
    {
      /* Both rejected probes clear the three scope fields.  */
      cp_parser_global_scope_opt (parser, false);
      goto general_expr;
    }
"""


def render(data):
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected unmodified GNU GCC 16.2 gcc/cp/parser.cc")
    source = data.decode()
    before, anchor, after = source.partition(ANCHOR)
    if not anchor or ANCHOR in after or "general_expr:" not in after:
        raise ValueError("unexpected template-argument parser")
    # Keep the original builtin file/line mappings of the tested cross build.
    header = '#line 1 "../../src/gcc/cp/parser.cc"\n'
    resume = "#line %d\n" % (before.count("\n") + 1)
    return (header + before + FAST + resume + anchor + after).encode()


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    opts = cli.parse_args()
    result = render((opts.source/"gcc/cp/parser.cc").read_bytes())
    with opts.output.open("xb") as f:
        f.write(result)
