#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate one isolated replacement of pt.cc. The shipping build never uses it."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

SOURCE = "d6232f9534b807d3d0368c1982c8995e0c1d5d1fe8009a2250eae51f8e7444c2"
COUNTERS = r"""namespace {
  static unsigned long long probes, other_tmpl, same_args, matched;
  static unsigned long long constraint_checks, pairs, identical_pairs;
  static unsigned long long lookups, hits;

  static void __attribute__((destructor))
  report_spec_counts ()
  {
    fprintf (stderr, "igcc-spec %llu %llu %llu %llu %llu %llu %llu %llu %llu\n",
             probes, other_tmpl, same_args, matched, constraint_checks,
             pairs, identical_pairs, lookups, hits);
  }
}

"""


def change(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"unexpected source near {old!r}")
    return text.replace(old, new)


def generate(text, mode):
    if sha256(text.encode()).hexdigest() != SOURCE:
        raise ValueError("expected the reviewed GNU 16.2 pt.cc")
    if mode == "control":
        return text

    start = text.index("bool\nspec_hasher::equal (")
    end = text.index("/* Returns a hash for a template TMPL", start)
    first, compare, rest = text[:start], text[start:end], text[end:]
    marker = "  ++comparing_specializations;"
    if mode == "count":
        first = change(first, "struct spec_hasher :", COUNTERS + "struct spec_hasher :")
        first = change(first, "  if (spec_entry *found = specializations->find (&elt))\n    return found->spec;",
                       "  ++lookups;\n  if (spec_entry *found = specializations->find (&elt))\n"
                       "    {\n      ++hits;\n      return found->spec;\n    }")
        compare = change(compare, marker, "  ++probes;\n  other_tmpl += (e1->tmpl != e2->tmpl);\n"
                         "  same_args += (e1->tmpl == e2->tmpl && e1->args == e2->args);\n" + marker)
        compare = change(compare, "      tree c1 =", "      ++constraint_checks;\n      tree c1 =")
        compare = change(compare, "  return equal;", "  matched += equal;\n  return equal;")
        rest = change(rest, "      if (! template_args_equal (ot, nt))",
                      "      ++pairs;\n      identical_pairs += (ot == nt);\n"
                      "      if (! template_args_equal (ot, nt))")
    elif mode == "early":
        # No global state or argument tree is touched on a mismatched template.
        # Keep source line numbers stable downstream of this function.
        compare = change(compare, "  int equal;\n\n", "  if (e1->tmpl != e2->tmpl)\n    return false;\n")
        compare = change(compare, "  equal = (e1->tmpl == e2->tmpl\n"
                         "\t   && comp_template_args (e1->args, e2->args));",
                         "  int equal = comp_template_args (e1->args, e2->args);\n")
    else:
        raise ValueError(mode)
    return first + compare + rest


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("control", "count", "early"))
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    new_source = generate(args.source.read_text(), args.mode)
    with args.output.open("x") as out:
        out.write(new_source)
