#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Isolate a first namespace probe with no using directives or inline children."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

SOURCE = "bd1ddecb6ee1f3d61c0187b6cdd8c19a6a0fa3312755170053d55574cbcfae9c"

COUNTERS = r"""namespace {
  static unsigned long long q_calls, q_direct, q_hits;
  static unsigned long long u_calls, u_direct, u_hits, u_resume;

  static void __attribute__((destructor))
  report_namespace_counts ()
  {
    fprintf (stderr, "igcc-namespace %llu %llu %llu %llu %llu %llu %llu\n",
             q_calls, q_direct, q_hits, u_calls, u_direct, u_hits, u_resume);
  }
}

"""

GUARD = """name && !modules_p () && !previous && !tentative
      && !value && !type && !deduping && !vec_safe_length (scopes)
      && !seen_p (scope) && !DECL_NAMESPACE_INLINEES (scope)"""


def change(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"unexpected source near {old!r}")
    return text.replace(old, new)


def generate(text, mode):
    if sha256(text.encode()).hexdigest() != SOURCE:
        raise ValueError("expected the reviewed GNU 16.2 name-lookup.cc")
    if mode == "control":
        return text
    if mode not in ("early", "count"):
        raise ValueError(mode)

    def count(code):
        return code if mode == "count" else ""

    before = "name_lookup::search_qualified (tree scope, bool usings)\n{\n"
    direct = (count("  ++q_calls;\n") +
              "  if (" + GUARD + "\n"
              "      && (!usings || !NAMESPACE_LEVEL (scope)->using_directives))\n"
              "    {\n"
              "      bool result = search_namespace_only (scope);\n" +
              count("      ++q_direct;\n      q_hits += result;\n") +
              "      dedup (false);\n"
              "      return result;\n"
              "    }\n\n")
    text = change(text, before, before+direct)

    # Only the first, unbranched step can skip the queue. On a miss, the
    # parent may reach this child again. Restore its seen mark first.
    before = "    queue_usings (queue, SCOPE_DEPTH (scope), level->using_directives);\n\n"
    direct = (count("  ++u_calls;\n") +
              "  if (queue.is_empty () && " + GUARD + "\n"
              "      && !NAMESPACE_LEVEL (scope)->using_directives)\n"
              "    {\n"
              "      bool result = search_namespace_only (scope);\n" +
              count("      ++u_direct;\n      u_hits += result;\n") +
              "      if (result || scope == global_namespace\n"
              "          || bool (want & LOOK_want::HIDDEN_FRIEND))\n"
              "        {\n"
              "          dedup (false);\n"
              "          return result;\n"
              "        }\n" + count("      ++u_resume;\n") +
              "      mark_seen (scope);\n"
              "      scope = CP_DECL_CONTEXT (scope);\n"
              "    }\n\n")
    text = change(text, before, before+direct)
    return change(text, "class name_lookup\n{", count(COUNTERS)+"class name_lookup\n{")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("control", "count", "early"))
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x") as out:
        out.write(generate(args.source.read_text(), args.mode))
