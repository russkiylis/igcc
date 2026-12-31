#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Add a temporary vector trace after parsing. Never time these images."""
from generate import START, render

END = "  return end_template_parm_list (parameter_list);"
TRACE = r"""  tree result = end_template_parm_list (parameter_list);
  fprintf (stderr, "parmtail-vector %d", TREE_VEC_LENGTH (result));
  for (int i = 0; i < TREE_VEC_LENGTH (result); ++i)
    {
      tree item = TREE_VEC_ELT (result, i);
      tree d = TREE_VALUE (item);
      if (d == error_mark_node)
        {
          fprintf (stderr, " !");
          continue;
        }
      const char *name = DECL_P (d) && DECL_NAME (d)
                         ? IDENTIFIER_POINTER (DECL_NAME (d)) : "_";
      int index = -1;
      if ((TREE_CODE (d) == TYPE_DECL || TREE_CODE (d) == TEMPLATE_DECL)
          && TREE_TYPE (d)
          && (TREE_CODE (TREE_TYPE (d)) == TEMPLATE_TYPE_PARM
              || TREE_CODE (TREE_TYPE (d)) == TEMPLATE_TEMPLATE_PARM))
        index = TEMPLATE_TYPE_IDX (TREE_TYPE (d));
      else if (TREE_CODE (d) == PARM_DECL && DECL_INITIAL (d)
               && TREE_CODE (DECL_INITIAL (d)) == TEMPLATE_PARM_INDEX)
        index = TEMPLATE_PARM_IDX (DECL_INITIAL (d));
      fprintf (stderr, " %s@%d", name, index);
    }
  fprintf (stderr, "\n");
  return result;"""


def traced(data, baseline=False, filename=None):
    text = render(data, baseline, filename)
    pos = text.index(END, text.index(START))
    return text[:pos] + TRACE + text[pos+len(END):]


if __name__ == "__main__":
    from argparse import ArgumentParser
    from pathlib import Path
    from generate import UNIT

    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--base", action="store_true")
    args = cli.parse_args()
    source = args.source / UNIT
    with args.output.open("x") as output:
        output.write(traced(source.read_bytes(), args.base, source))
