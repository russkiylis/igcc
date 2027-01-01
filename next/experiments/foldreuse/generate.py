#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate a GCC 16.2 C++ fold experiment without writing to the source tree."""
from argparse import ArgumentParser
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import os

HERE = Path(__file__).resolve().parent
MODES = ("paired", "lean", "audit")
SELECTOR = """static const bool igcc_active = [] {
  const char *s = getenv ("IGCC_TEST_FOLDREUSE");
  if (s == nullptr)
    return false;
  if (strcmp (s, "1") && strcmp (s, "0"))
    abort ();
  fprintf (stderr, "igcc-foldreuse-mode=%c\\n", *s);
  return *s == '1';
} ();"""


def change(text, before, after, count=1):
    if text.count(before) != count:
        raise ValueError(f"expected {count} matches for {before!r}")
    return text.replace(before, after)


def rows(mode):
    if mode not in MODES:
        raise ValueError("unknown variant")
    selector = SELECTOR if mode == "paired" else "static const bool igcc_active = true;"
    if mode == "audit":
        selector = "#define IGCC_FOLDREUSE_AUDIT\n" + selector
    return change((HERE / "rows.inc").read_text(), "// IGCC_FOLDREUSE_SELECTOR", selector)


def generate(root, mode):
    # The leaf experiment already pins cp-gimplify.cc and both walkers.
    spec = spec_from_file_location("foldreuse_leaf", HERE.parent / "seen/visit.py")
    leaf = module_from_spec(spec)
    spec.loader.exec_module(leaf)
    src = leaf.generate(root, "leaves").decode()
    src = change(src, "if (igcc_terminal_p (code))",
                 "if (igcc_active && igcc_terminal_p (code))", 2)
    src = change(src, "struct cp_fold_data\n", rows(mode) + "\nstruct cp_fold_data\n")
    src = change(src, "  hash_set<tree> pset;", "  igcc_walk_set pset;")
    src = change(src, "      fold_cache->empty ();", """      {
        igcc_caches[&fold_cache - fold_caches].reset ();
        fold_cache->empty ();
      }""")
    src = change(src, """  if (fold_cache == NULL)
    fold_cache = hash_map<tree, tree>::create_ggc (101);

  if (tree *cached = fold_cache->get (x))""", """  auto &recent = igcc_caches[&fold_cache - fold_caches];
  if (fold_cache == NULL)
    {
      recent.reset ();
      fold_cache = hash_map<tree, tree>::create_ggc (101);
    }

  if (tree *cached = recent.get (fold_cache, x))""")
    for pair in ("org_x, x", "x, x"):
        src = change(src, "fold_cache->put (" + pair + ");",
                     "recent.put (fold_cache, " + pair + ");")
    return src.encode()


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("mode", nargs="?", choices=(*MODES, "base"))
    args = cli.parse_args()
    mode = args.mode or os.environ.get("IGCC_FOLDREUSE_BUILD_MODE")
    source = args.root / "gcc/cp/cp-gimplify.cc"
    if mode == "base":
        from hashlib import sha256
        data = source.read_bytes()
        if sha256(data).hexdigest() != "579b5c69700abe1f667834457ef18456842237485532da1645227d4a27fc5b44":
            cli.error("expected GCC 16.2 cp-gimplify.cc")
    else:
        data = generate(args.root, mode)
    if not args.mode:
        if any(c in str(source) for c in ('"', '\\', '\n', '\r')):
            cli.error("unsupported GCC source path")
        data = f'#line 1 "{source}"\n'.encode() + data
    with args.out.open("xb") as output:
        output.write(data)
