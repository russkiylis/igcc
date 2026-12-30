#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Append first-use and definition events to a private copy of the regions experiment."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
spec = spec_from_file_location("regions_generator", HERE.parent / "generate.py")
regions = module_from_spec(spec)
spec.loader.exec_module(regions)
change = regions.change


def render(name, text):
    if name == "files":
        anchor = "/* A singly-linked list for all searches for a given file name, with"
        return change(text, anchor, (HERE / "feature.inc").read_text() + "\n" + anchor)
    anchor = '#include "internal.h"'
    text = change(text, anchor, anchor + '\nextern void igcc_feature (cpp_reader *, char, const cpp_hashnode *);')
    if name == "macro":
        # Hit the shared notification path before GCC marks the node used.
        # This covers defined(), where cb.used alone is insufficient.
        anchor = "  node->flags |= NODE_USED;"
        return change(text, anchor, "  igcc_feature (pfile, node->type == NT_VOID ? 'n' : 'u', node);\n" + anchor)
    if name != "directives":
        raise ValueError("unexpected unit")
    for anchor, kind in (
        ("      if (_cpp_create_definition (pfile, node, name_loc))", "d"),
        ("      if (pfile->cb.undef)\n\tpfile->cb.undef (pfile, pfile->directive_line, node);\n\n      /* Handle -Wkeyword-macro", "x"),
    ):
        text = change(text, anchor, f"      igcc_feature (pfile, '{kind}', node);\n" + anchor)
    for op in ("push", "pop"):
        anchor = f'  const auto node = push_pop_macro_common (pfile, "{op}");\n  if (!node)\n    return;'
        text = change(text, anchor, anchor + "\n  igcc_feature (pfile, 'x', node);")
    anchor = "      hp = tok->val.node.node;\n      if (hp->flags & NODE_POISONED)"
    return change(text, anchor, "      hp = tok->val.node.node;\n      igcc_feature (pfile, 'x', hp);\n      if (hp->flags & NODE_POISONED)")


def generate(root, out):
    regions.prepare(root, out)
    for n in ("files", "macro", "directives"):
        path = out / (n + ".cc")
        path.write_text(render(n, path.read_text()))


if __name__ == "__main__":
    generate(*map(Path, sys.argv[1:]))
