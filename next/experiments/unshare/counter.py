#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reproduce the separate Mac counting translation unit. Never used by build."""
from argparse import ArgumentParser
from pathlib import Path
from generate import render

intro = r"""
static unsigned long long cases[16];
static unsigned long long n_hashes, n_equals;
static void __attribute__((destructor)) study_report ()
{
  fprintf (stderr,"COUNT");
  for (auto n : cases)
    fprintf (stderr," %llu",n);
  fprintf (stderr," %llu %llu\n",n_hashes,n_equals);
}
static inline bool study_leaf (tree t)
{
  auto c = TREE_CODE_CLASS (TREE_CODE (t));
  return c == tcc_type || c == tcc_constant || c == tcc_declaration;
}
"""
visit = """  ++cases[(TREE_VISITED (t) ? 2 : 0) + (study_leaf (t) ? 1 : 0) + (data ? 4 : 0)];
"""
table = r"""  ++cases[13];
  if (c->temp_htab)
    fprintf (stderr, "TABLE %zu %zu\n",
             c->temp_htab->elements (), c->temp_htab->size ());
"""
mostly = """  ++cases[8 + (data ? 2 : 0) + (study_leaf (t) ? 1 : 0)];
"""
names = ('first_expr','first_leaf','seen_expr','seen_leaf','deep_first_expr','deep_first_leaf',
         'deep_seen_expr','deep_seen_leaf','mostly_expr','mostly_leaf','deep_mostly_expr',
         'deep_mostly_leaf','lookups','contexts','unshare','unshare_leaf','hash_calls','equal_calls')


def instrument(root):
    header, source = render(root, base=True).split("\n", 1)
    lines = source.split("\n")
    def insert(line, text):
        lines[line-1] = text+f'#line {line}\n'+lines[line-1]
    insert(236,intro)
    insert(984,visit)
    insert(947,mostly)
    insert(419,table)
    insert(662,'      ++cases[12];\n')
    insert(1099,'  ++cases[14]; if (expr && study_leaf(expr)) ++cases[15];\n')
    insert(22234,'  ++n_hashes;\n')
    insert(22241,'  ++n_equals;\n')
    return header+"\n"+"\n".join(lines)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    opts = cli.parse_args()
    data = instrument(opts.source)
    with opts.output.open("x") as f:
        f.write(data)
    print("COUNT", *names)
