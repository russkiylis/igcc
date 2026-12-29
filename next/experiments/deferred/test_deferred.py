#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import redirect_stdout
from io import StringIO
import unittest

import verify_deferred as v


class TestEvidence(unittest.TestCase):
    def setUp(self):
        self.data, self.ids = v.read()

    def verify(self):
        with redirect_stdout(StringIO()):
            v.verify(self.data, self.ids)

    def test_coverage(self):
        self.verify()
        counters = [v.counters(t["counters"]) for t in self.data["checks"].values()]
        self.assertEqual(sum(counters), 175804)
        self.assertEqual(len(counters), 11)

    def test_late_difference(self):
        self.data["checks"]["settings.cpp"]["counters"]["disagree"] = 1
        with self.assertRaisesRegex(ValueError, "inconsistent decisions"):
            self.verify()

    def test_impossible_overlap(self):
        c = self.data["checks"]["lexer"]["counters"]
        c.update(overlap=1, yes=0)
        with self.assertRaisesRegex(ValueError, "inconsistent decisions"):
            self.verify()

    def test_outputs(self):
        for field in ("stderr", "deps", "obj"):
            row = self.data["checks"]["unused"]
            product = row["products"]["reuse"]
            expected = product[field]
            product[field] = "a"*64
            with self.assertRaisesRegex(ValueError, "different products"):
                self.verify()
            product[field] = expected

    def test_wrong_control(self):
        self.ids["cc1plus"]["reuse"] = self.ids["cc1plus"]["control"]
        with self.assertRaisesRegex(ValueError, "compiler mismatch"):
            self.verify()

    def test_missing_pair(self):
        self.data["timing"]["lexer"]["rows"].pop()
        with self.assertRaisesRegex(ValueError, "pair count"):
            self.verify()

    def test_wrong_source(self):
        for mode in v.MODES:
            with self.assertRaisesRegex(ValueError, "expected igcc exp2"):
                v.generate(b"wrong file", mode)


if __name__ == "__main__":
    unittest.main()
