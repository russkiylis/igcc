#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep a stock GCC 16.2 fold cache as overflow and lifetime sentinel in every mode."""
from argparse import ArgumentParser
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"seen"))
import visit


def change(text,before,after):
    if text.count(before)!=1:
        raise ValueError("unexpected source at "+repr(before[:38]))
    return text.replace(before,after)


def generate(root):
    # Use the same terminal-node walk as lab4. No parser or client needed.
    s=visit.generate(root,"leaves").decode()
    decl="static GTY((deletable)) hash_map<tree, tree> *fold_caches[3];"
    s=change(s,decl,decl+"\n\n"+(HERE/"slots.inc").read_text())
    s=change(s,"      fold_cache->empty ();","""      {
        igcc_fold_slots[&fold_cache - fold_caches].reset (false);
        fold_cache->empty ();
      }""")
    s=change(s,"""  auto& fold_cache = get_fold_cache (flags);
  if (fold_cache == NULL)
    fold_cache = hash_map<tree, tree>::create_ggc (101);

  if (tree *cached = fold_cache->get (x))""","""  auto& fold_cache = get_fold_cache (flags);
  auto &recent = igcc_fold_slots[&fold_cache - fold_caches];
  if (fold_cache == NULL)
    {
      recent.reset (true);
      fold_cache = hash_map<tree, tree>::create_ggc (101);
    }

  if (tree *cached = recent.get (fold_cache, x))""")
    for pair in ("org_x, x","x, x"):
        s=change(s,"fold_cache->put ("+pair+");","recent.put (fold_cache, "+pair+");")
    return s.encode()


if __name__=="__main__":
    ap=ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("out",type=Path)
    opt=ap.parse_args()
    data=generate(opt.root)
    with opt.out.open("xb") as dest:
        dest.write(data)
