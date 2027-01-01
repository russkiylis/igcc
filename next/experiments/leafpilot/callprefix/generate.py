#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Avoid materializing an unchanged call-clobber prefix during local DF rescans."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODES = ("base", "trial", "paired", "audit")
PINS = {
    "df-scan.cc": "ded9f1492d06364e32669846c8ca29bced387035e5629fd465d6675c0144561d",
    "df.h": "15903c1080da45b1d99b2f4868f25c9a1b7d0bbd3b88659cc7b143e6e45c7a56",
    "rtl.h": "0dc2f54d53a6149d7bb6363dc1a947101c7003e1154233b6b0d417cddd1f7f3e",
    "hard-reg-set.h": "115f8f2adef71b952c390ab0c8ec8c70bf0251dd9f72dfa9bf95f3b596991631",
    "function-abi.h": "fc4c8187f35641bda6c3b9c94eb28254491a8a234392dd681b30da24f4a10cce",
    "alloc-pool.h": "0c667b8aee5aa002b2d859fd6e50120c5d84c7ed782af5e04c83fa5be8821eda",
}
PREFIX = """struct igcc_call_prefix
{
  df_ref after;
  unsigned order;
  unsigned count;
  bool materialized;
};

"""
SELECT = r'''static const bool igcc_call_active = [] () {
  const char *s = getenv ("IGCC_TEST_CALLPREFIX");
  if (!s)
    return false;
  if ((s[0] != '0' && s[0] != '1') || s[1])
    abort ();
  fprintf (stderr, "igcc-callprefix-mode=%c\n", s[0]);
  return s[0] == '1';
} ();

'''
GUARD = """  if (!igcc_match_call_defs (igcc_prefix, collection_rec, bb, insn_info, flags,
                             callee_abi, defs_generated))
"""
SORT = """  // Without the prefix, a two-element vector uses different sorting
  // and duplicate-compression rules. Restore it before any nontrivial sort.
  if (igcc_prefix && igcc_prefix->count
      && (collection_rec->def_vec.length () > 1
          || (collection_rec->def_vec.length () == 1
              && DF_REF_CLASS (collection_rec->def_vec[0]) != DF_REF_REGULAR)))
    {
      igcc_materialize_defs (collection_rec, insn_info, bb, *igcc_prefix);
      igcc_prefix->materialized = true;
    }

"""
VERIFY = """  igcc_call_prefix prefix = {};
  bool allow = (!CHECKING_P && !GATHER_STATISTICS && !flag_checking
                && !abort_if_fail && !dump_file && CALL_P (insn)
                && insn_info && insn_info->insn == insn);
  // IGCC_BEFORE
  df_insn_refs_collect (collection_rec, bb, insn_info, allow ? &prefix : nullptr);
  if (prefix.count)
    {
      df_ref defs = prefix.materialized ? insn_info->defs : prefix.after;
      bool same = (df_refs_verify (&collection_rec->def_vec, defs, false)
                   && df_refs_verify (&collection_rec->use_vec, insn_info->uses, false)
                   && df_refs_verify (&collection_rec->eq_use_vec, insn_info->eq_uses, false)
                   && df_mws_verify (&collection_rec->mw_vec, insn_info->mw_hardregs, false));
      if (!same && !prefix.materialized)
        igcc_materialize_defs (collection_rec, insn_info, bb, prefix);
      // IGCC_AFTER
      return same;
    }
"""
DECL = """static void df_insn_refs_collect (class df_collection_rec*,
\t\t\t\t  basic_block, struct df_insn_info *);"""
CALL = """df_get_call_refs (class df_collection_rec *collection_rec,
                  basic_block bb,
                  struct df_insn_info *insn_info,
                  int flags)"""
COLLECT = """df_insn_refs_collect (class df_collection_rec *collection_rec,
\t\t      basic_block bb, struct df_insn_info *insn_info)"""


def transform(text, mode):
    if mode not in MODES:
        raise ValueError("unknown mode")
    if mode == "base":
        return text
    edits = []

    def replace(pattern, body, start=0, end=None):
        if text.count(pattern, start, end) != 1:
            raise ValueError("unexpected source anchor " + pattern[:48])
        left = text.index(pattern, start, end)
        right = left + len(pattern)
        if (left and text[left - 1] != "\n") or text[right] != "\n":
            raise ValueError("expected whole-line change")
        edits.append((left, right + 1, body.rstrip("\n") + "\n"))

    def insert(pattern, body):
        if text.count(pattern) != 1:
            raise ValueError("unexpected insertion point")
        point = text.index(pattern)
        edits.append((point, point, body))

    insert('#include "system.h"', "#define INCLUDE_ALGORITHM\n")
    insert("class df_collection_rec\n{", PREFIX)
    replace(DECL, DECL[:-2] + ",\n                                  igcc_call_prefix * = nullptr);")
    insert("/* Get call's extra defs and uses", (HERE / "prefix.inc").read_text() + "\n")
    replace(CALL, CALL[:-1] + ", igcc_call_prefix *igcc_prefix)")
    start = text.index(CALL)
    loop = "  for (i = 0; i < FIRST_PSEUDO_REGISTER; i++)"
    stop = text.index("  /* Record the registers used to pass arguments", start)
    original = text[text.index(loop, start):stop].rstrip("\n")
    # Keep the complete ordinary loop as the fallback, including global
    # registers, sibling calls, fake calls and the stack pointer.
    indented = "\n".join("  " + line.expandtabs(8) if line else "" for line in original.splitlines())
    replace(original, GUARD + indented, start, stop)
    replace(COLLECT, COLLECT[:-1] + ",\n                      igcc_call_prefix *igcc_prefix)")
    start = text.index(COLLECT)
    stop = text.index("\n}", start)
    call = "    df_get_call_refs (collection_rec, bb, insn_info, flags);"
    replace(call, call[:-2] + ", igcc_prefix);", start, stop)
    finish = "  df_canonize_collection_rec (collection_rec);"
    replace(finish, SORT + finish, start, stop)
    start = text.index("static bool\ndf_insn_refs_verify (")
    stop = text.index("\n}", start)
    before = after = ""
    if mode == "paired":
        insert("/* Return true if the existing insn refs information", SELECT)
        before = "  allow = allow && igcc_call_active;\n"
    if mode == "audit":
        insert("/* Return true if the existing insn refs information",
               (HERE / "audit.inc").read_text() + "\n")
        before = """  unsigned start_order = df->ref_order;
  ++igcc_calls.calls;
  igcc_calls.enabled += allow;
"""
        after = """      igcc_check_candidate (collection_rec, bb, insn_info, start_order, prefix, same);
"""
    body = VERIFY.replace("  // IGCC_BEFORE\n", before).replace("      // IGCC_AFTER\n", after)
    replace("  df_insn_refs_collect (collection_rec, bb, insn_info);", body, start, stop)
    for at, resume, code in sorted(edits, reverse=True):
        line = text[:resume].count("\n") + 1
        text = text[:at] + code + f"#line {line}\n" + text[resume:]
    return text


def render(root, mode):
    path = root / "gcc/df-scan.cc"
    if any(ord(c) < 32 or c in ('"', '\\') for c in str(path)):
        raise ValueError("unsafe source path")
    raw = {k: (root / "gcc" / k).read_bytes() for k in PINS}
    if {k: sha256(v).hexdigest() for k, v in raw.items()} != PINS:
        raise ValueError("expected pinned GCC 16.2 DF, ABI and allocation sources")
    return f'#line 1 "{path}"\n' + transform(raw["df-scan.cc"].decode(), mode)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("destination", type=Path)
    cli.add_argument("mode", choices=MODES)
    args = cli.parse_args()
    root = args.root.resolve(strict=True)
    if args.destination.resolve().is_relative_to(root):
        cli.error("choose a destination outside the source tree")
    text = render(root, args.mode)
    with args.destination.open("x") as out:
        out.write(text)
