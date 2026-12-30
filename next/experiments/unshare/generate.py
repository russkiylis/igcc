#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a private GNU GCC 16.2 variant with a root-only unshare_expr shortcut."""
from argparse import ArgumentParser
import difflib
from hashlib import sha256
from pathlib import Path

PINS = {
    "gimplify.cc":"3523597d6b6312178f97af2f41aabb60e0a9d07ed588e368b14a3f899d2729e0",
    "tree.cc":"275abbcfa647cc6c122b11aaf03582a674e499452ad56a5b574d1808c8bc9c6d",
    "tree.h":"65c8b4d692804d7cc2d5883f7f919eb027c739c35ca48b984c239c8926f80b6c",
    "tree.def":"a4e197d6980769233efcddbe92f5464591e5d27c042f3a4fd1156fee8877439d"
}
ANCHOR = "\nunshare_expr (tree expr)\n{\n"
FAST = """  /* mostly_copy_tree_r leaves these roots intact and stops the
     walk before any language hook.  None has siblings in walk_tree_1.  */
  if (!expr || TYPE_P (expr) || DECL_P (expr) || CONSTANT_CLASS_P (expr))
    return expr;
"""


def render(root, base=False, diff=False):
    for name, expected in PINS.items():
        path = root/"gcc"/name
        data = path.read_bytes()
        if sha256(data).hexdigest() != expected:
            raise ValueError("expected GNU GCC 16.2 gcc/"+name)
        if name == "gimplify.cc":
            source, filename = data.decode(), path
    head, anchor, tail = source.partition(ANCHOR)
    if not anchor or ANCHOR in tail or not tail.startswith("  walk_tree (&expr, mostly_copy_tree_r, NULL, NULL);"):
        raise ValueError("unexpected unshare_expr")
    prefix = head+anchor
    if diff:
        return "".join(difflib.unified_diff(source.splitlines(True), (prefix+FAST+tail).splitlines(True),
                                            "a/gcc/gimplify.cc", "b/gcc/gimplify.cc"))
    guard = "" if base else FAST+"#line %d\n" % (prefix.count("\n")+1)
    return '#line 1 "' + str(filename) + '"\n' + prefix + guard + tail


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--base",action="store_true")
    mode.add_argument("--diff",action="store_true")
    args = parser.parse_args()
    result = render(args.source,args.base,args.diff)
    with args.output.open("x") as f:
        f.write(result)
