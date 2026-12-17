#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Negative controls for the recorded class lookup experiment."""
import unittest

from check_filter import HERE, check_projects, check_qt, load, shadow


class FilterEvidence(unittest.TestCase):
    def setUp(self):
        self.data = load(HERE / "shadow.json")
        self.build = load(HERE / "filter-build.json")
        self.series = load(HERE / "filter-screen.json")

    def check(self):
        return check_qt(self.data, self.build, self.series)

    def test_shadow_kept_the_original_search(self):
        totals, score = self.check()
        self.assertEqual(totals["steps"], 76874344)
        self.assertEqual(totals["skipped"], 43526773)
        self.assertEqual(score["matches"], 8)
        self.data["rows"]["core"]["counters"]["wrong"] = 1
        with self.assertRaisesRegex(ValueError, "predicted absent"):
            self.check()

    def test_independent_counter(self):
        self.data["rows"]["moc"]["counters"]["steps"] += 1
        with self.assertRaisesRegex(ValueError, "independent counter"):
            self.check()

    def test_no_timing_with_counters(self):
        self.build["cc1plus"] = self.data["shadow"]["cc1plus"]
        self.series["drivers"]["candidate"]["cc1plus_sha256"] = self.build["cc1plus"]
        with self.assertRaisesRegex(ValueError, "timed and shadow"):
            self.check()

    def test_reject_changes_to_the_patch(self):
        self.data["shadow"]["layers"]["filter"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "patch mismatch"):
            self.check()

    def test_diagnostic_retention(self):
        signal = shadow.SIGNAL + b"1 0 0 0 0 0 0 0 0 0\n"
        counters, warning = shadow.parse(b"a\n" + signal + b"b")
        shadow.validate(counters)
        self.assertEqual(warning, b"a\nb")
        with self.assertRaises(ValueError):
            shadow.parse(signal * 2)

    def test_cross_check_both_sides(self):
        for index in (0, 1):
            rows = [load(HERE / f"data/ryzen-{key}.json") for key in ("filter", "again")]
            self.assertFalse(check_projects(*rows, self.build["cc1plus"], 12)["advance"])
            qt = next(r for r in rows[index]["trials"] if r["name"] == "qcustomplot")
            qt["outputs"]["stderr"] = "1" * 64
            with self.assertRaisesRegex(ValueError, "qcustomplot diagnostics"):
                check_projects(*rows, self.build["cc1plus"], 12)

    def test_timing_uses_the_same_inputs(self):
        rows = [load(HERE / f"data/ryzen-{key}.json") for key in ("filter", "again")]
        for row in rows:
            row["trials"][0]["flags"].append("-DNEW_INPUT=1")
        with self.assertRaisesRegex(ValueError, "input differs"):
            check_projects(*rows, self.build["cc1plus"], 12)


if __name__ == "__main__":
    unittest.main()
