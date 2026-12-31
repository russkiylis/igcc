#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Skip a disjoint prefix of ordinary method overloads in GCC 16.2."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

UNIT = "gcc/cp/class.cc"
PIN = "0135f647b3eb56012696bf53ae8fd842f71cfb2ccf33c67efcee5c274f2429a8"
ANCHOR = "  for (ovl_iterator iter (current_fns); iter; ++iter)"
TRIAL = r"""  static const bool igcc_enabled = [] () {
    const char *mode = getenv ("IGCC_TEST_METHODSET");
    const bool enabled = mode && mode[0] == '1';
    if (mode)
      fprintf (stderr, "igcc-methodset-mode=%d\n", enabled ? 1 : 0);
    return enabled;
  } ();
  ovl_iterator igcc_first (current_fns);
  if (igcc_enabled && current_fns && !via_using
      && TREE_CODE (method) == FUNCTION_DECL && DECL_IOBJ_MEMBER_FUNCTION_P (method)
      && !DECL_CONSTRUCTOR_P (method) && !DECL_DESTRUCTOR_P (method)
      && !DECL_CONV_FN_P (method) && !processing_template_decl
      && !flag_checking && param_use_canonical_types && !seen_error ())
    {
      ovl_iterator test = igcc_first;
      unsigned count = 0;
      while (test && count < 8)
        ++count, ++test;
      if (count == 8)
        {
          tree args = TREE_CHAIN (TYPE_ARG_TYPES (TREE_TYPE (method)));
          for (; igcc_first; ++igcc_first)
            {
              tree fn = *igcc_first;
              if (TREE_CODE (fn) != FUNCTION_DECL || igcc_first.using_p ()
                  || !DECL_IOBJ_MEMBER_FUNCTION_P (fn) || DECL_CONSTRUCTOR_P (fn)
                  || DECL_DESTRUCTOR_P (fn) || DECL_CONV_FN_P (fn))
                break;
              tree a = TREE_CHAIN (TYPE_ARG_TYPES (TREE_TYPE (fn)));
              tree b = args;
              while (a && b && a != b && TREE_VALUE (a) == TREE_VALUE (b))
                a = TREE_CHAIN (a), b = TREE_CHAIN (b);
              if (!a || !b || a == b)
                break;
              tree x = TREE_VALUE (a);
              tree y = TREE_VALUE (b);
              if (!x || !y || !TYPE_P (x) || !TYPE_P (y)
                  || TREE_CODE (x) == TYPE_ARGUMENT_PACK || TREE_CODE (y) == TYPE_ARGUMENT_PACK
                  || !TYPE_CANONICAL (x) || !TYPE_CANONICAL (y)
                  || TYPE_CANONICAL (x) == TYPE_CANONICAL (y))
                break;
            }
        }
    }
  for (ovl_iterator iter = igcc_first; iter; ++iter)"""


def render(data, baseline=False):
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected GCC 16.2 class.cc")
    raw = data.decode()
    if baseline:
        return raw
    if raw.count(ANCHOR) != 1:
        raise ValueError("unexpected add_method loop")
    return raw.replace(ANCHOR, TRIAL+"\n#line 1287")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--base", action="store_true")
    args = parser.parse_args()
    path = args.source/UNIT
    result = render(path.read_bytes(), args.base)
    with args.output.open("x") as out:
        out.write(f'#line 1 "{path}"\n' + result)
