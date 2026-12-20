#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate an isolated GNU 16.2 constraint.cc variant without touching the release build."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

UPSTREAM = "9ddf0f85f0e7ddd8d1795f8414c7147e697159675a2b96fbca940fc471b0bdf2"

COUNT = r"""namespace {
  static unsigned long long map_calls, map_present, map_shallow, map_single, map_sparse;

  static void __attribute__((destructor))
  report_map_counts ()
  {
    fprintf (stderr, "igcc-map %llu %llu %llu %llu %llu\n",
             map_calls, map_present, map_shallow, map_single, map_sparse);
  }
}

"""

FAST = """  /* The one-level wrapper is normally discarded.  make_tree_vec
     clears all slots, including gaps before this argument.  */
  if (depth == 1 && !TREE_CHAIN (map))
    {
      int level, index;
      template_parm_level_and_index (TREE_VALUE (map), &level, &index);
      gcc_checking_assert (level == 1 && index >= 0);
      tree single = make_tree_vec (index + 1);
      TREE_VEC_ELT (single, index) = TREE_PURPOSE (map);
      return single;
    }

"""


def generate(text, mode):
    if sha256(text.encode()).hexdigest() != UPSTREAM:
        raise ValueError("expected GNU 16.2 constraint.cc")
    if mode == "control":
        return text
    head = text.index("static tree\nget_mapped_args (")
    body = text.index("  tree map = ATOMIC_CONSTR_MAP (t);", head)
    insert = text.index("  /* Place each argument", body)
    if mode == "early":
        return text[:insert] + FAST + text[insert:]
    if mode == "count":
        counters = """  ++map_present;
  map_shallow += depth == 1;
  if (depth == 1 && !TREE_CHAIN (map))
    {
      int lev, pos;
      template_parm_level_and_index (TREE_VALUE (map), &lev, &pos);
      gcc_assert (lev == 1 && pos >= 0);
      ++map_single;
      map_sparse += pos > 0;
    }

"""
        return text[:head] + COUNT + text[head:body] + "  ++map_calls;\n" + text[body:insert] + counters + text[insert:]
    raise ValueError(mode)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("control", "early", "count"))
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    data = generate(a.source.read_text(), a.mode)
    with a.output.open("x") as f:
        f.write(data)
