#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate one private pt.cc. No caching or mutation of GCC's tree structures."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

HERE=Path(__file__).resolve().parent
PIN="d6232f9534b807d3d0368c1982c8995e0c1d5d1fe8009a2250eae51f8e7444c2"
SIGNATURE="tree\ntsubst (tree t, tree args, tsubst_flags_t complain, tree in_decl)\n{"
OLD="""\t\tquals = cp_type_quals (arg) | cp_type_quals (t);

\t\treturn cp_build_qualified_type
\t\t  (arg, quals, complain | tf_ignore_bad_quals);"""
NEW="""                int added = cp_type_quals (t);
                if (igcc_subst == SUBST_QUALS && added == TYPE_UNQUALIFIED)
                  return arg;
                quals = cp_type_quals (arg) | added;
                tree result = cp_build_qualified_type
                  (arg, quals, complain | tf_ignore_bad_quals);
                if (igcc_subst == SUBST_COUNT)
                  {
                    ++igcc_subst_totals.substituted;
                    if (added == TYPE_UNQUALIFIED)
                      {
                        ++igcc_subst_totals.plain;
                        if (result != arg)
                          abort ();
                      }
                    else
                      ++igcc_subst_totals.qualified;
                    igcc_subst_totals.unchanged += (result == arg);
                  }
                return result;"""
ENTRY="""static tree igcc_full_substitution (tree, tree, tsubst_flags_t, tree);

"""+SIGNATURE+"""
  if (igcc_subst == SUBST_COUNT)
    ++igcc_subst_totals.calls;
  if (igcc_subst >= SUBST_FLAT && t && TREE_CODE (t) == TEMPLATE_TYPE_PARM)
    {
      if (igcc_subst == SUBST_COUNT)
        ++igcc_subst_totals.parameters;
      if (tree found = igcc_plain_argument (t, args, complain))
        {
          if (igcc_subst == SUBST_COUNT)
            {
              tree control = igcc_full_substitution (t, args, complain, in_decl);
              if (control != found)
                abort ();
              ++igcc_subst_totals.matched;
            }
          return found;
        }
    }
  return igcc_full_substitution (t, args, complain, in_decl);
}

static tree
igcc_full_substitution (tree t, tree args, tsubst_flags_t complain, tree in_decl)
{"""


def generate(data):
    if sha256(data).hexdigest()!=PIN:
        raise ValueError("expected GCC 16.2.0 pt.cc")
    src=data.decode()
    if src.count(SIGNATURE)!=1 or src.count(OLD)!=1:
        raise ValueError("unexpected substitution body")
    part=(HERE/"parameter.inc").read_text()
    return src.replace(SIGNATURE,part+"\n"+ENTRY).replace(OLD,NEW).encode()


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("source",type=Path)
    cli.add_argument("out",type=Path)
    args=cli.parse_args()
    result=generate((args.source/"gcc/cp/pt.cc").read_bytes())
    with args.out.open("xb") as target:
        target.write(result)
