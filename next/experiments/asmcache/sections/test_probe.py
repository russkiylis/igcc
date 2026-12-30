# SPDX-License-Identifier: GPL-3.0-or-later
from types import SimpleNamespace
from unittest import TestCase, main
import probe as p


class Intervals(TestCase):
    def setUp(self):
        self.start = b"prefix"
        self.gap = b"\t.section\t.rodata\n"
        self.base = SimpleNamespace(assembly=b"XY" + self.gap + b"Zend",
                                    index=[(0, 1), (1, 2), (20, 21)])
        self.stats = dict(first_skipped=2, new_cut=6, omitted=2, discarded=dict(equal=True))
        self.raw = self.start + self.gap + p.POISON + b"end"

    def test_byte_exact(self):
        r = p.compare(self.base, self.raw, b"2 6\n3 24\n", self.stats)
        self.assertIsNone(r["first"])
        self.assertEqual(r["counts"], {"same": 2})

    def test_directive(self):
        self.stats["discarded"]["equal"] = False
        r = p.compare(self.base, self.raw.replace(self.gap, b""), b"2 6\n3 6\n", self.stats)
        self.assertEqual(r["first"]["kind"], "missing_rodata")
        self.assertEqual(r["first"]["after"], 2)

    def test_shift_across_boundary(self):
        # Even identical concatenated bytes fail when individual gaps disagree.
        r = p.compare(self.base, self.raw, b"2 6\n3 23\n", self.stats)
        self.assertIsNotNone(r["first"])

    def test_marks(self):
        for log in (b"", b"2 6\n3 25", b"2 6\n3 4", b"1 6\n3 6", b"2 5\n3 6"):
            with self.assertRaises(ValueError):
                p.compare(self.base, self.raw, log, self.stats)

    def test_reader(self):
        self.assertEqual(len({p.generate(k) for k in p.MODES}), 3)
        self.assertIn(b"in_section = nullptr;", p.generate("forget"))
        for mode in p.MODES:
            self.assertIn(b"guard partial assembly", p.generate(mode))


if __name__ == "__main__":
    main()
