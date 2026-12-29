#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Patch only cp_fold_data and its two private callbacks in GCC 16.2."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = "gcc/cp/cp-gimplify.cc"
PINS = {SOURCE:"579b5c69700abe1f667834457ef18456842237485532da1645227d4a27fc5b44",
        "gcc/cp/tree.cc":"bcbb26d75542ef869b48aaec71ce9eb80ead71d94de25535e5e2a366bd826fae",
        "gcc/tree.cc":"275abbcfa647cc6c122b11aaf03582a674e499452ad56a5b574d1808c8bc9c6d"}


def generate(root,mode="trial"):
    inputs = {name:(root/name).read_bytes() for name in PINS}
    if {name:sha256(raw).hexdigest() for name, raw in inputs.items()} != PINS:
        raise ValueError("expected GCC 16.2 C++ fold and both walkers")
    src = inputs[SOURCE].decode()
    marker = "struct cp_fold_data\n{\n  hash_set<tree> pset;"
    if src.count(marker)!=1:
        raise ValueError("set declaration")
    predicate=(HERE/"terminal.inc").read_text()
    if mode=="trial":
        controls=(HERE/"visits.inc").read_text()
        if controls.count("// IGCC_TERMINAL_PREDICATE\n")!=1:
            raise ValueError("missing terminal predicate")
        predicate=controls.replace("// IGCC_TERMINAL_PREDICATE\n",predicate)
        declaration=marker.replace("hash_set<tree>", "igcc_visit_set")
    elif mode=="leaves":
        declaration=marker
    else:
        raise ValueError("unknown variant")
    src = src.replace(marker,predicate+"\n"+declaration)
    for anchor,field in (("  /* No need to look into types or unevaluated operands.","early"),
                         ("  *stmt_p = stmt = cp_fold (*stmt_p, data->flags);","folded")):
        if src.count(anchor)!=1:
            raise ValueError(anchor)
        gate="(igcc_visit.mask & igcc_terminal) && " if mode=="trial" else ""
        count="      if (igcc_visit.count)\n        ++igcc_visits."+field+";\n" if mode=="trial" else ""
        src = src.replace(anchor, """  if ("""+gate+"""igcc_terminal_p (code))
    {
      *walk_subtrees = 0;
"""+count+"""      return NULL_TREE;
    }
"""+anchor)
    return src.encode()


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source",type=Path)
    cli.add_argument("dest",type=Path)
    cli.add_argument("--mode",choices=("trial","leaves"),default="trial")
    args = cli.parse_args()
    data=generate(args.source,args.mode)
    with args.dest.open("xb") as out:
        out.write(data)
