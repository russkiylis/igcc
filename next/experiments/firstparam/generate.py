#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Select an early proof of different parameter lists in one GCC test binary."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path

UNIT = "gcc/cp/decl.cc"
PIN = "33f719a5572008e9a7cc4194294d3971bdf62e23e2e2840115eaa09f301c6728"
SIG = "tree\nduplicate_decls (tree newdecl, tree olddecl, bool hiding, bool was_hidden)\n"
BODY = "static tree __attribute__ ((noinline))\nigcc_full_decls (tree newdecl, tree olddecl, bool hiding, bool was_hidden)\n"
SWITCH = r"""static tree igcc_full_decls (tree, tree, bool, bool);

tree
duplicate_decls (tree newdecl, tree olddecl, bool hiding, bool was_hidden)
{
  static const bool enabled = [] () {
    const char *mode = getenv ("IGCC_TEST_FIRSTPARAM");
    const bool use = mode && mode[0] == '1';
    if (mode)
      fprintf (stderr, "igcc-firstparam-mode=%d\n", use ? 1 : 0);
    return use;
  } ();

  /* A different canonical type at the first parameter forces both
     decls_match and the later ambiguity check to reject this pair.
     Retain the complete check for structural comparisons and diagnostics.  */
  if (enabled
      && TREE_CODE (newdecl) == FUNCTION_DECL
      && TREE_CODE (olddecl) == FUNCTION_DECL
      && !DECL_IS_UNDECLARED_BUILTIN (olddecl)
      && !DECL_EXTERN_C_P (olddecl) && !DECL_EXTERN_C_P (newdecl)
      && TREE_CODE (TREE_TYPE (newdecl)) == FUNCTION_TYPE
      && TREE_CODE (TREE_TYPE (olddecl)) == FUNCTION_TYPE
      && !flag_checking && param_use_canonical_types
      && (!DECL_UNIQUE_FRIEND_P (newdecl)
          || !DECL_FRIEND_CONTEXT (newdecl)
          || !get_constraints (newdecl))
      && (!DECL_UNIQUE_FRIEND_P (olddecl)
          || !DECL_FRIEND_CONTEXT (olddecl)
          || !get_constraints (olddecl))
      && !FNDECL_USED_AUTO (newdecl) && !FNDECL_USED_AUTO (olddecl)
      && !seen_error ())
    {
      tree p1 = TYPE_ARG_TYPES (TREE_TYPE (newdecl));
      tree p2 = TYPE_ARG_TYPES (TREE_TYPE (olddecl));
      tree r1 = TREE_TYPE (TREE_TYPE (newdecl));
      tree r2 = TREE_TYPE (TREE_TYPE (olddecl));
      if (p1 && p2 && p1 != p2 && r1 && r2
          && (r1 == r2 || (TYPE_P (r1) && TYPE_P (r2)
                            && TYPE_CANONICAL (r1) && TYPE_CANONICAL (r2))))
        {
          tree a = TREE_VALUE (p1);
          tree b = TREE_VALUE (p2);
          if (a != b && a && b && TYPE_P (a) && TYPE_P (b)
              && TREE_CODE (a) != TYPE_ARGUMENT_PACK
              && TREE_CODE (b) != TYPE_ARGUMENT_PACK
              && TYPE_CANONICAL (a) && TYPE_CANONICAL (b)
              && TYPE_CANONICAL (a) != TYPE_CANONICAL (b))
            return NULL_TREE;
        }
    }
  return igcc_full_decls (newdecl, olddecl, hiding, was_hidden);
}

"""


FIRST_RETURN = "      tree r1 = TREE_TYPE (TREE_TYPE (newdecl));"
PREFIX = """      while (p1 && p2 && p1 != p2 && TREE_VALUE (p1) == TREE_VALUE (p2))
        {
          p1 = TREE_CHAIN (p1);
          p2 = TREE_CHAIN (p2);
        }
"""


def render(data, filename, baseline=False, prefix=False):
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected pristine GNU GCC 16.2 gcc/cp/decl.cc")
    text = data.decode()
    if text.count(SIG) != 1:
        raise ValueError("unexpected duplicate_decls signature")
    if baseline and prefix:
        raise ValueError("select only one generator mode")
    if not baseline:
        if SWITCH.count(FIRST_RETURN) != 1:
            raise ValueError("unexpected prefix anchor")
        selector = SWITCH.replace(FIRST_RETURN, PREFIX + FIRST_RETURN) if prefix else SWITCH
        line = text.count("\n", 0, text.index(SIG)) + 1
        text = text.replace(SIG, selector + f"#line {line}\n" + BODY)
    return f'#line 1 "{filename}"\n' + text


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--base", action="store_true")
    cli.add_argument("--prefix", action="store_true",
                     default=os.environ.get("IGCC_EXPERIMENT_ARGPREFIX") == "1")
    args = cli.parse_args()
    path = args.source / UNIT
    text = render(path.read_bytes(), path, args.base, args.prefix)
    with args.output.open("xb") as out:
        out.write(text.encode())
