#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Test a local reuse of decl_needed_p in one iteration over one deferred C++ function."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

PIN = "0838a9ad55067b3b663caf6fb1164db14e3aab9a3ed636ecbbb6014529eaf28c"
MODES = ("control", "reuse", "count")
FIELDS = ("passes", "visits", "saved", "primary", "secondary", "overlap", "yes", "disagree", "expands")
FIRST = """\t  import_export_decl (decl);
\t  if (DECL_NOT_REALLY_EXTERN (decl)
\t      && DECL_INITIAL (decl)
\t      && decl_needed_p (decl))"""
LOCAL = """\t  import_export_decl (decl);
\t  // Lifetime ends at the bottom of this iteration. With
\t  // DECL_NOT_REALLY_EXTERN, clearing DECL_EXTERNAL on this
\t  // symbol or an alias cannot change DECL_REALLY_EXTERN.
\t  const bool igcc_asked = (DECL_NOT_REALLY_EXTERN (decl)
\t                             && DECL_INITIAL (decl));
\t  const bool igcc_needed = igcc_asked && decl_needed_p (decl);
\t  if (igcc_needed)"""
SECOND = """\t  if (!DECL_EXTERNAL (decl)
\t      && decl_needed_p (decl)
\t      && !TREE_ASM_WRITTEN (decl)"""
REUSE = SECOND.replace("decl_needed_p (decl)", "(igcc_asked ? igcc_needed : decl_needed_p (decl))")
CHECK = """\t  igcc_count.primary += igcc_asked;
\t  bool igcc_again = false;
\t  if (!DECL_EXTERNAL (decl))
\t    {
\t      ++igcc_count.secondary;
\t      igcc_again = decl_needed_p (decl);
\t      if (igcc_asked)
\t        {
\t          ++igcc_count.overlap;
\t          igcc_count.yes += igcc_needed;
\t          igcc_count.disagree += igcc_needed != igcc_again;
\t        }
\t    }
\t  if (igcc_again
\t      && !TREE_ASM_WRITTEN (decl)"""


def generate(source, mode):
    if mode not in MODES or sha256(source).hexdigest() != PIN:
        raise ValueError("expected igcc exp2 gcc/cp/decl2.cc and known mode")
    if mode == "control":
        return source
    before, marker, body = source.decode().partition("\nc_parse_final_cleanups (void)\n")
    if not marker:
        raise ValueError("missing finalization")
    changes = [(FIRST, LOCAL), (SECOND, REUSE if mode == "reuse" else CHECK)]
    if mode == "count":
        start = "  int retries = 0;"
        trace = "  struct { unsigned long long "+", ".join(FIELDS)+"; } igcc_count = {};\n"
        stop = "  at_eof = 3;"
        report = ('  fprintf (stderr, "igcc-deferred'+" %llu"*len(FIELDS)+'\\n",\n           '+
                  ",\n           ".join("igcc_count."+f for f in FIELDS)+");\n")
        changes.extend(((start, trace+start),
                        ("      reconsider = false;", "      reconsider = false;\n      ++igcc_count.passes;"),
                        ("\t  /* Does it need synthesizing?", "\t  ++igcc_count.visits;\n\t  /* Does it need synthesizing?"),
                        ("\t  cgraph_node *node = cgraph_node::get_create (decl);",
                         "\t  ++igcc_count.saved;\n\t  cgraph_node *node = cgraph_node::get_create (decl);"),
                        ("\t      expand_or_defer_fn (decl);", "\t      ++igcc_count.expands;\n\t      expand_or_defer_fn (decl);"),
                        (stop,report+stop)))
    for old, new in changes:
        if body.count(old) != 1:
            raise ValueError(("expected one replacement", repr(old)))
        body = body.replace(old, new)
    return (before+marker+body).encode()


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=MODES)
    cli.add_argument("input", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    result = generate(args.input.read_bytes(), args.mode)
    with args.output.open("xb") as out:
        out.write(result)
