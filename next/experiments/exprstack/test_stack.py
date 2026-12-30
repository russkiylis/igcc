#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the generated C++ lifetime changes in a small ASan + UBSan model."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

from generate import CHANGES, SLOT, render

MODEL = r"""
#include <cassert>
#include <new>
#include <type_traits>
struct cp_expr {
  static unsigned calls;
  void *value;
  unsigned long position;
  bool decimal;
  cp_expr () : value(nullptr), position(0), decimal(false) { ++calls; }
};
unsigned cp_expr::calls;
struct cp_parser_expression_stack_entry {
  cp_expr lhs;
  int lhs_type, tree_type, prec;
  unsigned long loc;
  unsigned char flags;
};

@slot@

constexpr unsigned size = 12;
using eager = cp_parser_expression_stack_entry[size];
using lazy = cp_parser_expression_slot[size];
static_assert (sizeof (lazy) == sizeof (eager), "slot size");
static_assert (alignof (lazy) == alignof (eager), "slot alignment");

void test(unsigned stop) {
  cp_expr::calls = 0;
  eager control;
  assert (cp_expr::calls == size);
  lazy stack;
  assert (cp_expr::calls == size);
  auto *sp = stack;
  auto *marker = stack + stop / 2;
  cp_parser_expression_stack_entry current;
  for (int round = 0; round < 100; ++round) {
    for (unsigned i = 0; i < stop; ++i) {
      current.lhs.value = &control[i];
      current.lhs.position = i * 32 + round;
      current.lhs.decimal = (i + round) % 2;
      current.lhs_type = round;
      current.tree_type = round + 3;
      current.prec = i + 1;
      current.loc = round * 123 + i;
      current.flags = (i * 9 + round) & 255;
      control[i] = current;
      @push@
      ++sp;
    }
    if (round == 99) return;  // Exit during error recovery with live entries.
    for (unsigned i = stop; i-- > 0;) {
      --sp;
      @pop@
      auto &ref = control[i];
      assert ((sp == marker) == (i == stop / 2));
      assert (ref.lhs.value == current.lhs.value);
      assert (ref.lhs.position == current.lhs.position);
      assert (ref.lhs.decimal == current.lhs.decimal);
      assert (ref.lhs_type == current.lhs_type);
      assert (ref.tree_type == current.tree_type);
      assert (ref.prec == current.prec);
      assert (ref.loc == current.loc);
      assert (ref.flags == current.flags);
    }
    assert (sp == stack && cp_expr::calls == size + 1);
  }
}
int main() {
  for (unsigned i = 0; i <= size; ++i)
    test(i);
}
"""


class StackTest(unittest.TestCase):
    def test_pin(self):
        for base in (False, True):
            with self.assertRaises(ValueError):
                render(b"unrecognized source", base)

    def test_lifetime(self):
        data = MODEL.replace("@slot@", SLOT).replace("@push@", CHANGES[-2][1]).replace("@pop@", CHANGES[-1][1])
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/"model.cc").write_text(data)
            cmd = [os.environ.get("CXX", "clang++"), "-std=c++14", "-O1", "-g", "-Wall", "-Wextra",
                   "-Werror", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                   "-fno-omit-frame-pointer", "model.cc", "-o", "model"]
            subprocess.run(cmd, cwd=d, check=True, timeout=60)
            subprocess.run([root/"model"], cwd=d, check=True, timeout=30)


if __name__ == "__main__":
    unittest.main()
