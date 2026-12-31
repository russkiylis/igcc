#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the generated grammar and independent memory calculations."""
from hashlib import sha256
import re
import unittest

from edges import CASES, source
from verify_edges import verify


def fixture():
    cases = {}
    for name in CASES:
        rows = [{"base": [40, 20, 4000, 10], "step": [50, 10, 6048, 5]},
                {"step": [60, 10, 8096, 20], "base": [80, 40, 4000, 30]}]
        cases[name] = dict(input=sha256(source(name).encode()).hexdigest(), products=["a" * 64] * 3,
                           rows=rows)
    return dict(images={"base": "b" * 64, "step": "c" * 64}, checking=False, reverse=False, cases=cases)


class Edges(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual(len(CASES), 16)
        self.assertEqual(CASES["empty-349526"], 349526)
        self.assertEqual(CASES["empty-699051"], 699051)
        for name, size in CASES.items():
            text = source(name)
            tokens = text.count(";") if name.startswith("empty-") else len(re.findall(r"\w+|[^\s\w]", text))
            self.assertEqual(tokens + 1, size, name)  # Include EOF.

    def test_signed_changes(self):
        result = verify(fixture(), 2)
        self.assertEqual(result["median_alias_saved_mib"], -3)
        self.assertTrue(all(row["wall_ratio"] == 1 for row in result["cases"].values()))

    def test_invalid(self):
        for error in ("input", "order", "time", "missing", "flags"):
            with self.subTest(error=error), self.assertRaises(ValueError):
                data = fixture()
                case = data["cases"]["aliases-100000"]
                if error == "input":
                    case["input"] = "e" * 64
                elif error == "order":
                    case["rows"].reverse()
                elif error == "time":
                    case["rows"][0]["step"][2] = False
                elif error == "missing":
                    data["cases"].pop("aliases-50000")
                elif error == "flags":
                    data["checking"] = 1
                verify(data, 2)


if __name__ == "__main__":
    unittest.main()
