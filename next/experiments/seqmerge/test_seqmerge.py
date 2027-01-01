# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

import generate as g
import summary

# Offline oracle uses a dense array of pointers. The measured comparison, in
# contrast, obtains the original definition from a verified source checkout.
REFERENCE = """
static void merge_tlist(tlist **head, tlist *item, int copy) {
  tlist *entries[96];
  unsigned n = 0;
  for (auto *p = *head; p; p = p->next)
    entries[n++] = p;
  while (item) {
    tlist *next = item->next;
    bool present = false;
    for (unsigned i = 0; i < n; ++i)
      if (candidate_equal_p(entries[i]->expr, item->expr)) {
        present = true;
        if (!entries[i]->writer)
          entries[i]->writer = item->writer;
      }
    if (!present)
      entries[n++] = copy ? new_tlist(nullptr, item->expr, item->writer) : item;
    item = next;
  }
  *head = n ? entries[0] : nullptr;
  for (unsigned i = 0; i < n; ++i)
    entries[i]->next = i+1 < n ? entries[i+1] : nullptr;
}
"""


class Merge(unittest.TestCase):
    def test_dense_oracle(self):
        with TemporaryDirectory() as folder:
            base = Path(folder).resolve()
            (base/"original.inc").write_text(REFERENCE)
            (base/"selected.inc").write_bytes(g.variant(b"", "fused"))
            subprocess.run(["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                            "-DAUDIT", "-O2", "-I",base, g.HERE/"exercise.cc", "-o",base/"test"],
                           check=True)
            self.assertEqual(subprocess.check_output([base/"test"],timeout=30), b"equal traces 69696\n")

    def test_results(self):
        for name in summary.MODES:
            raw = (g.HERE/"results"/f"amd64-{name}.txt").read_text()
            self.assertEqual(tuple(summary.rows(raw)), summary.SIZES)
            for changed in (raw[:-21], raw+raw, raw.replace("0 0 ", "0 0 nan ", 1)):
                with self.assertRaises(ValueError):
                    summary.rows(changed)

    def test_reject_modified_source(self):
        with self.assertRaises(ValueError):
            g.split(b"static void merge_tlist(){}")
        with self.assertRaises(ValueError):
            g.variant(b"","unrecognized")


if __name__ == "__main__":
    unittest.main()
