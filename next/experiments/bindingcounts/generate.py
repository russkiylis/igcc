#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Observe early class lookup while still running both original searches."""
from argparse import ArgumentParser
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = spec_from_file_location("binding_trial", HERE.parent/"earlytypes/generate.py")
early = module_from_spec(spec)
spec.loader.exec_module(early)

TRACK = r"""
namespace {
  using igcc_word = unsigned long long;
  struct igcc_visits {
    igcc_word fields, methods;
  };
  struct igcc_class_counts {
    igcc_word calls, bases, attempts, hits, mismatch;
    igcc_visits proof, original;
    igcc_word size_hist[6];
    ~igcc_class_counts () {
      fprintf (stderr, "binding-counts %llu %llu %llu %llu %llu %llu %llu %llu %llu",
               calls, bases, attempts, hits, mismatch, proof.fields, proof.methods,
               original.fields, original.methods);
      for (auto x : size_hist) fprintf (stderr, " %llu", x);
      fprintf (stderr, "\n");
    }
  };
  static igcc_class_counts igcc_log;
  static igcc_visits *igcc_active;
}
"""
BEGIN = """  ++igcc_log.calls;
  igcc_visits *igcc_saved = igcc_active;
  igcc_active = &igcc_log.proof;
  bool igcc_absent = false;
  const auto igcc_start = igcc_active->fields + igcc_active->methods;"""
BEFORE_GCC = """  if (igcc_absent)
    {
      ++igcc_log.hits;
      const auto n = igcc_active->fields + igcc_active->methods - igcc_start;
      ++igcc_log.size_hist[!n ? 0 : n<4 ? 1 : n<16 ? 2 : n<64 ? 3 : n<256 ? 4 : 5];
    }
  igcc_active = igcc_absent ? &igcc_log.original : nullptr;"""
AFTER_GCC = """  igcc_active = igcc_saved;
  if (igcc_absent && (type_binding || value_binding)) ++igcc_log.mismatch;"""


def render(data, baseline=False):
    raw = early.render(data, baseline=True)
    if baseline:
        return raw
    trial = early.TRIAL
    for old, new in (
        ("  class_type = scope->this_entity;", "  class_type = scope->this_entity;\n" + BEGIN),
        ("!BINFO_N_BASE_BINFOS (TYPE_BINFO (class_type))",
         "(!BINFO_N_BASE_BINFOS (TYPE_BINFO (class_type)) || (++igcc_log.bases, false))"),
        ("      tree f;", "      ++igcc_log.attempts;\n      tree f;"),
        ("if (DECL_NAME (f) == name", "if ((++igcc_active->fields, DECL_NAME (f) == name)"),
        ("return nullptr;", "igcc_absent = true;"),
        ("  /* Get the type binding.", BEFORE_GCC + "\n  /* Get the type binding."),
    ):
        if trial.count(old) != 1:
            raise ValueError("early proof has changed")
        trial = trial.replace(old, new)
    # Keep line coordinates for diagnostics. The original lookup_member pair
    # must always execute so we can observe every predicted absence.
    lines = [row+"\n" for row in raw.split("\n")[:-1]]
    def after(line, text):
        lines[line-1] += text+"\n#line %d\n"%(line+1)
    after(37, TRACK)
    after(1839, "    {\n      if (igcc_active) ++igcc_active->methods;")
    after(1842, "    }")
    after(1853, "      if (igcc_active) ++igcc_active->fields;")
    after(6109, AFTER_GCC)
    return "".join(lines).replace(early.ANCHOR, trial+"\n#line 6103")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--base", action="store_true")
    args = parser.parse_args()
    path = args.source/early.UNIT
    result = render(path.read_bytes(), args.base)
    with args.output.open("x") as out:
        out.write(f'#line 1 "{path}"\n' + result)
