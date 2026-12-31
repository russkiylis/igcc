#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Test a single proof of absence before the two class-scope lookups."""
from argparse import ArgumentParser
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path

UNIT = "gcc/cp/name-lookup.cc"
PIN = "bd1ddecb6ee1f3d61c0187b6cdd8c19a6a0fa3312755170053d55574cbcfae9c"
ANCHOR = """  class_type = scope->this_entity;

  /* Get the type binding.  */"""
TRIAL = """  class_type = scope->this_entity;

  /* In the innermost open class, complete_type cannot instantiate the
     main variant and currently_open_class cannot select another class.
     Without bases, a miss in both lists rules out both bindings.  Never
     reuse this answer across declarations.  */
  if (class_type == current_class_type
      && TYPE_BEING_DEFINED (class_type)
      && !COMPLETE_TYPE_P (class_type)
      && TYPE_MAIN_VARIANT (class_type) == class_type
      && TYPE_BINFO (class_type)
      && BINFO_TYPE (TYPE_BINFO (class_type)) == class_type
      && !BINFO_N_BASE_BINFOS (TYPE_BINFO (class_type))
      && !modules_p ()
      && !IDENTIFIER_CONV_OP_P (name))
    {
      tree f;
      for (f = TYPE_FIELDS (class_type); f; f = DECL_CHAIN (f))
        if (DECL_NAME (f) == name
            || (TREE_CODE (f) == FIELD_DECL && ANON_AGGR_TYPE_P (TREE_TYPE (f))))
          break;
      if (!f)
        {
          vec<tree, va_gc> *mv = CLASSTYPE_MEMBER_VEC (class_type);
          if (!mv || !member_vec_linear_search (mv, name))
            return nullptr;
        }
    }

  /* Get the type binding.  */"""


def render(data, baseline=False, keep_lines=False):
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected pristine GNU GCC 16.2 gcc/cp/name-lookup.cc")
    source = data.decode()
    if source.count(ANCHOR) != 1:
        raise ValueError("expected one get_class_binding anchor")
    if baseline:
        return source
    insertion = TRIAL
    if keep_lines:
        line = source[:source.index(ANCHOR)].count("\n") + ANCHOR.count("\n") + 1
        marker = ANCHOR.splitlines()[-1]
        insertion = TRIAL.replace(marker, f"#line {line}\n" + marker)
    return source.replace(ANCHOR, insertion)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--base", action="store_true")
    parser.add_argument("--diff", action="store_true")
    args = parser.parse_args()
    path = args.source / UNIT
    data = path.read_bytes()
    result = render(data, args.base, keep_lines=not args.diff)
    if args.diff:
        result = "".join(unified_diff(data.decode().splitlines(True), result.splitlines(True),
                                      "a/" + UNIT, "b/" + UNIT))
    else:
        result = f'#line 1 "{path}"\n' + result
    with args.output.open("xb") as output:
        output.write(result.encode())
