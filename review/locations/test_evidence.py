#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Negative controls for the location measurements."""
import unittest

import evidence as e
import probe


class Locations(unittest.TestCase):
    def setUp(self):
        self.data = e.load(e.HERE / "probe.json")

    def test_counts(self):
        totals = e.verify(self.data)
        self.assertEqual(totals["hashes"] - totals["probes"], 7076895)
        self.assertEqual(totals["visited"], 7863424)

    def test_impossible_growth(self):
        for field, delta in (("visited", -128), ("scanned", 1), ("hashes", -1), ("grown", 1),
                             ("blocks", -1), ("rebuilds", 1)):
            row = self.data["rows"]["core"]["counters"]
            row[field] += delta
            with self.subTest(field), self.assertRaises(ValueError):
                e.verify(self.data)
            row[field] -= delta

    def test_separate_warnings(self):
        line = b"igcc-loc-v1 69 52 69 17 0 0 1 0 0\n"
        _, residual = probe.parse(b"warning\n" + line + b"note\n")
        self.assertEqual(residual, b"warning\nnote\n")
        for bad in (b"", line + line, line.replace(b" 52", b" -1")):
            with self.assertRaises(ValueError):
                probe.parse(bad)

    def test_layer(self):
        build = e.load(e.HERE / "locorder-build.json")
        del build["layers"]["locindex"]
        with self.assertRaises(ValueError):
            e.check_build(self.data["control"], build, "locorder")

    def test_missing_position_check(self):
        doc = e.load(e.HERE / "locorder-diagnostics.json")
        del doc["rows"]["2-pch"]["unicode"]
        with self.assertRaises(ValueError):
            e.check_diagnostics(doc, self.data["control"], "locorder", doc["builds"]["locorder"])

    def test_instrument_not_timed(self):
        with self.assertRaises(ValueError):
            e.check_screen(self.data["control"], self.data["locprobe"], "locindex",
                           self.data["locprobe"], {}, {}, {})


if __name__ == "__main__":
    unittest.main()
