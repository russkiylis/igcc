#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Isolate the nested fold experiment in one pinned GCC 16.2 translation unit."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

UNIT = "gcc/cp/constraint.cc"
PIN = "9ddf0f85f0e7ddd8d1795f8414c7147e697159675a2b96fbca940fc471b0bdf2"

KEY = """
/* During a fold, a single ARGUMENT_PACK_SELECT is advanced in place.
   Snapshot the pack *and* position for satisfaction only.  Substitution
   must still see the original selection, including the full parameter
   pack for expressions such as sizeof...(Ts).

   On the first cache lookup, TMPL_ARG indexes the copied levels.  On
   the second one, a substituted mapping alone may identify the full
   pack even when two local requires-expression parameters differ.
   Include the selections there too.  Do not retain a selector in
   either entry.  */
static tree
igcc_nested_key (tree args, tree &selections)
{
  tree key = args;
  int depth = TMPL_ARGS_DEPTH (args);
  for (int level = 1; level <= depth; ++level)
    {
      tree v = TMPL_ARGS_LEVEL (args, level);
      if (!v)
        continue;
      for (int i = 0; i != TREE_VEC_LENGTH (v); ++i)
        {
          tree p = TREE_VEC_ELT (v, i);
          if (!p || TREE_CODE (p) != ARGUMENT_PACK_SELECT)
            continue;

          if (key == args)
            {
              key = copy_template_args (args);
              /* A pair in slot zero would look like another level.  */
              if (!TMPL_ARGS_HAVE_MULTIPLE_LEVELS (args))
                {
                  tree outer = make_tree_vec (1);
                  TREE_VEC_ELT (outer, 0) = key;
                  key = outer;
                }
            }

          tree pair = make_tree_vec (2);
          TREE_VEC_ELT (pair, 0) = ARGUMENT_PACK_SELECT_FROM_PACK (p);
          TREE_VEC_ELT (pair, 1) = size_int (ARGUMENT_PACK_SELECT_INDEX (p));
          TMPL_ARG (key, level, i) = pair;
          tree item = make_tree_vec (4);
          TREE_VEC_ELT (item, 0) = size_int (level);
          TREE_VEC_ELT (item, 1) = size_int (i);
          TREE_VEC_ELT (item, 2) = pair;
          TREE_VEC_ELT (item, 3) = selections;
          selections = item;
        }
    }
  return key;
}

"""

def generate(root):
    data = (root / UNIT).read_bytes()
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected unmodified GCC 16.2 "+UNIT)
    s = data.decode()
    edits = [
        ("  bool diagnose_unsatisfaction;\n", "  bool diagnose_unsatisfaction;\n  bool nested_req_p = false;\n"),
        ("      ninfo.initial_parms = TREE_TYPE (t);",
         "      info.nested_req_p = true;\n      ninfo.initial_parms = TREE_TYPE (t);"),
        ("static tree\nsatisfy_atom (tree t, tree args, sat_info info)\n",
         KEY + "static tree\nsatisfy_atom (tree t, tree args, sat_info info)\n"),
        ("  satisfaction_cache cache (t, args, info);",
         """  tree selections = NULL_TREE;
  tree key = info.nested_req_p ? igcc_nested_key (args, selections) : args;
  satisfaction_cache cache (t, key, info);"""),
        ("  satisfaction_cache inst_cache (t, /*args=*/NULL_TREE, info);",
         "  satisfaction_cache inst_cache (t, selections, info);"),
        ("\tgcc_assert (!e->args);\n\treturn hash_atomic_constraint (e->atom);",
         """\thashval_t val = hash_atomic_constraint (e->atom);
\treturn e->args ? iterative_hash_template_arg (e->args, val) : val;"""),
        ("\tgcc_assert (!e1->args && !e2->args);\n\treturn atomic_constraints_identical_p (e1->atom, e2->atom);",
         """\treturn (template_args_equal (e1->args, e2->args)
\t\t&& atomic_constraints_identical_p (e1->atom, e2->atom));"""),
    ]
    for old,new in edits:
        if s.count(old)!=1:
            raise ValueError("unexpected context: "+old)
        s = s.replace(old,new)
    return s.encode()


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source",type=Path)
    cli.add_argument("output",type=Path)
    opt = cli.parse_args()
    data = generate(opt.source)
    with opt.output.open("xb") as f:
        f.write(data)
