#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the only assembly operation allowed in this backend study."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rebuild import join, split_ranges, POISON


class Rebuild(unittest.TestCase):
    def setUp(self):
        self.start = b"\t.file\t\"settings.cpp\"\n"
        self.block = b"\t.text\n\t.type\t_Z1fv, @function\n_Z1fv:\nmovl $2, %eax\n\t.size\t_Z1fv, .-_Z1fv\n"
        self.before = self.start+self.block
        self.changed = self.before.replace(b"$2", b"$12")
        self.partial = self.changed+POISON+b"not to be assembled"
        self.event = (2, len(self.start), len(self.before), len(self.start), len(self.changed))

    def test_replacement(self):
        with TemporaryDirectory() as d:
            old, partial, dest = (Path(d)/k for k in ("old", "partial", "new"))
            tail = b"\t.section\t.rodata\n"
            old.write_bytes(self.before+tail)
            partial.write_bytes(self.partial)
            r = join(old, partial, dest, self.event, 10)
            self.assertEqual(dest.read_bytes(), self.changed+tail)
            self.assertEqual(old.read_bytes(), self.before+tail)
            self.assertEqual(r["old_bytes"]+1, r["new_bytes"])
            with self.assertRaises(FileExistsError):
                join(old, partial, dest, self.event, 10)

    def test_reject(self):
        for invalid in (self.partial.replace(b"settings", b"SETTINGs"), self.partial.replace(b"_Z1f", b"_Z1g"),
                        self.partial.replace(b".text", b".data"), self.changed, self.before+POISON,
                        self.partial.replace(b".size", b".xxxx"), self.partial.replace(POISON, b"")):
            with self.assertRaises(ValueError):
                split_ranges(self.before, invalid, self.event, 10)
        for pos, wrong in [(0, 0), (0, 10), (1, -1), (2, len(self.before)+1), (3, 1), (4, 9)]:
            event = list(self.event)
            event[pos] = wrong
            with self.assertRaises(ValueError):
                split_ranges(self.before, self.partial, event, 10)


if __name__ == "__main__":
    unittest.main()
