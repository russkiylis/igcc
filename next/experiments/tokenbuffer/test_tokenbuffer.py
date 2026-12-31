#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check that only the main lexer changes and validate memory reports."""
from hashlib import sha256
from unittest.mock import patch
import unittest

import generate as gen
from verify import QT, verify


def fixture(reverse=False):
    data = {"images": {"base": "1" * 64, "step": "2" * 64}, "platform": "linux",
            "reverse": reverse, "cases": {}}
    for name in reversed(QT) if reverse else QT:
        records = [{"base": [200, 100, 12288, 80], "step": [220, 100, 10240, 70]},
                   {"step": [160, 80, 8192, 50], "base": [200, 100, 12288, 80]}]
        data["cases"][name] = dict(input="3" * 64, products=["4" * 64] * 3,
                                   rows=records[::-1] if reverse else records)
    return data


class TokenBuffer(unittest.TestCase):
    def test_generator(self):
        append = gen.PUSH + "\n" + gen.NEXT + "\n"
        tail = "}\nvoid unrelated () {\n" + append + "}"
        text = "cp_lexer_new_main (void)\n{\n" + append + "  XDELETEVEC (raw_data_buf);\n" + tail
        data = text.encode()
        with self.assertRaises(ValueError):
            gen.render(data)
        with patch.object(gen, "PIN", sha256(data).hexdigest()):
            self.assertEqual(gen.render(data, True), text)
            rendered = gen.render(data, filename="src.cc")
            self.assertTrue(rendered.startswith('#line 1 "src.cc"\n'))
            self.assertIn("#line 4\n" + gen.NEXT, rendered)
            self.assertEqual(rendered.count(gen.STEP), 1)
            self.assertTrue(rendered.endswith(tail))

    def test_medians(self):
        first = verify(fixture(), 2)
        second = verify(fixture(True), 2, fixture())
        self.assertEqual(first["first_pairs"]["saved_mib"], 2)
        self.assertEqual(second["first_pairs"]["saved_mib"], 4)
        self.assertEqual(first["all"]["saved_mib"], 3)
        self.assertEqual(first["all"]["rss_wins"], 6)
        self.assertAlmostEqual(first["all"]["wall_ratio"], .95)

    def test_invalid(self):
        for kind in ("rss", "order", "missing", "image", "input", "product", "unit"):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                data = fixture(True)
                case = data["cases"]["image"]
                if kind == "rss":
                    case["rows"][1]["step"][2] = False
                elif kind == "order":
                    case["rows"].reverse()
                elif kind == "missing":
                    data["cases"].pop("instance")
                elif kind == "image":
                    data["images"]["step"] = "f" * 64
                elif kind == "input":
                    case["input"] = "d" * 64
                elif kind == "product":
                    case["products"][0] = "b" * 64
                elif kind == "unit":
                    data["platform"] = "unknown"
                verify(data, 2, fixture())


if __name__ == "__main__":
    unittest.main()
