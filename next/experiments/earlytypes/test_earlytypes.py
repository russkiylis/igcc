#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check source pinning, report rejection and independently known ratios."""
from copy import deepcopy
from hashlib import sha256
import unittest
from unittest.mock import patch

import generate
from verify import verify
from scale import CASES, source
from compare import DIAGNOSTICS, QT


def digest(text):
    return sha256(text.encode()).hexdigest()


def sample(trial, cases):
    def record(text, good=True):
        return {"input": digest(text), "products": [int(not good), digest("diagnostic"),
                digest("assembly") if good else None, digest("dependency") if good else None]}

    data = {"images": {"base": digest("base"), trial: digest("leaf")}, "cases": {}}
    for case in cases:
        result = record(source(case) if case in CASES else case)
        result["rows"] = [{"base": [40, 20], trial: [20, 10]}, {trial: [60, 10], "base": [40, 40]}]
        data["cases"][case] = result
    if trial == "stack":
        data["diagnostics"] = {key: record(text + "\n", ok)
                               for key, (ok, text) in DIAGNOSTICS.items()}
    return data


class EarlyTypes(unittest.TestCase):
    def test_pin_and_line_numbers(self):
        text = "prefix\n" + generate.ANCHOR + "\nsuffix\n"
        with self.assertRaises(ValueError):
            generate.render(text.encode())
        with patch.object(generate, "PIN", digest(text)):
            self.assertEqual(generate.render(text.encode(), baseline=True), text)
            changed = generate.render(text.encode(), keep_lines=True)
            self.assertIn("#line 4\n  /* Get the type binding.  */\nsuffix", changed)
            self.assertEqual(changed.count("return nullptr;"), 1)

    def test_recompute(self):
        data = verify(sample("leaf", CASES), sample("stack", QT), 2)
        self.assertEqual(data["qt"]["wall"], {"median_ratio": 1, "wins": 3, "pairs": 6})
        self.assertEqual(data["methods-4096"]["cpu"], {"median_ratio": .375, "wins": 2, "pairs": 2})

    def test_tamper(self):
        samples = sample("leaf", CASES), sample("stack", QT)
        for error in ("identity", "order", "input", "time", "status", "count", "case", "diag"):
            with self.subTest(error=error), self.assertRaises(ValueError):
                a, b = deepcopy(samples)
                record = a["cases"]["fields-512"]
                if error == "identity":
                    b["images"]["stack"] = digest("different")
                elif error == "order":
                    record["rows"].reverse()
                elif error == "input":
                    record["input"] = digest("unrelated")
                elif error == "time":
                    record["rows"][0]["base"][1] = True
                elif error == "status":
                    record["products"][0] = 1
                elif error == "count":
                    record["rows"].pop()
                elif error == "case":
                    b["cases"].pop("state")
                elif error == "diag":
                    b["diagnostics"].clear()
                verify(a, b, 2)


if __name__ == "__main__":
    unittest.main()
