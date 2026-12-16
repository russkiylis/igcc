#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the saved experiment. Optionally exercise the actual patch on sorted keys."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import count
from count import require, quick

HERE = Path(__file__).resolve().parent


def validate(counts, build, run, published):
    total = count.verify(counts)
    control = counts["builds"]["control"]
    require(build["variant"] == "pivot" and build["patch"] == quick.digest(HERE / "pivot.patch"),
            "wrong code")
    for key in ("base", "manifest", "jobs"):
        require(control[key] == build[key], "different build input")
    require(control["cc1plus"] != build["cc1plus"], "identical compilers")
    for side, name, info in (("base", "control", control), ("candidate", "pivot", build)):
        entry = run["drivers"][side]
        require(entry["cc1plus_sha256"] == info["cc1plus"] and entry["name"] == name,
                "wrong frontend")
    manifest = json.loads(quick.LIST.read_text())
    quick.check_reference(manifest, published)
    for key in ("archive_sha256", "dependencies", "rebased_headers", "cases_sha256"):
        require(run[key] == published[key], "different workload")
    score = quick.summarize(manifest, run)
    require(score["matches"] == score["diagnostics"] == score["original_matches"] == 8,
            "different object or diagnostic")
    return total, score


def exercise():
    """Extract both loop bodies. Force even stale offsets before every call."""
    diff = (HERE / "pivot.patch").read_text().splitlines()[3:]
    before, after = ("\n".join(s[1:] for s in diff if s.startswith(mark)) for mark in "-+")
    read = "unsigned pivot = positions[key];"
    require(after.count(read) == 1, "unexpected patch")
    after = after.replace(read, "positions[key] = forced; " + read)
    source = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
using tree = unsigned;
#define OVL_NAME(x) (x)
#define NULL_TREE 0
struct members {
  unsigned n;
  unsigned length() const { return n; }
  unsigned operator[](unsigned i) const {
    if (i >= n) abort();
    return 2*i+2;
  }
};
static unsigned original(members *member_vec, tree name) {
  ORIGINAL
  return NULL_TREE;
}
static unsigned experiment(members *member_vec, tree name, unsigned forced) {
  EXPERIMENT
  return NULL_TREE;
}
int main() {
  unsigned tests = 0;
  for (unsigned n = 0; n <= 128; ++n) {
    members current{n};
    for (unsigned q = 1; q <= 2*n+1; ++q) {
      unsigned expected = q % 2 ? 0 : q;
      if (original(&current, q) != expected) return 1;
      for (unsigned p = 0; p <= n+2; ++p) {
        unsigned forced = (p == n+2 ? ~0u : p);
        if (experiment(&current, q, forced) != expected) return 2;
        ++tests;
      }
    }
  }
  printf("%u synthetic lookups OK\n", tests);
}
"""
    source = source.replace("ORIGINAL", before).replace("EXPERIMENT", after)
    with tempfile.TemporaryDirectory() as d:
        exe = Path(d) / "check"
        subprocess.run(["c++", "-std=c++11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-x", "c++", "-", "-o", exe], input=source, text=True, check=True)
        subprocess.run([exe], check=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--exercise", action="store_true", help="run a small synthetic C++ check")
    args = ap.parse_args()
    if args.exercise:
        exercise()
    totals, summary = validate(*(json.loads(f.read_text()) for f in
                                 (HERE / "result.json", HERE / "pivot-build.json",
                                  HERE / "screen.json", quick.BASE / "quick.json")))
    print("Ordered lookups", totals["ordered"], "matching offsets", totals["hints"] + totals["repeat_gap"])
    print(summary)
