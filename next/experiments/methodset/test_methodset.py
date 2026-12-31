#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from collections import Counter
import os
from pathlib import Path
import re
import unittest

from check import CASES as EDGE_CASES
from generate import ANCHOR, UNIT, render
from run import CASES, SUITE, source


class MethodSet(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("GCC16_SOURCE"), "requires GCC 16.2 source tree")
    def test_source(self):
        raw = (Path(os.environ["GCC16_SOURCE"])/UNIT).read_bytes()
        self.assertEqual(render(raw, True), raw.decode())
        before, after = raw.decode().split(ANCHOR)
        probe = render(raw)
        self.assertTrue(probe.startswith(before))
        self.assertTrue(probe.endswith(after))
        self.assertEqual(probe.count(SUITE.selector),1)
        self.assertEqual(probe.count(SUITE.marker.decode()),1)
        self.assertIn("for (ovl_iterator iter = igcc_first; iter; ++iter)",probe)

    def test_guards(self):
        with self.assertRaises(ValueError):
            render(b"other")
        with self.assertRaises(ValueError):
            source("short-0")
        self.assertEqual(len(set(CASES)), len(CASES))
        self.assertTrue(set(SUITE.defaults) <= set(CASES))
        self.assertEqual({c[1] for c in EDGE_CASES}, {True,False})

    def test_width(self):
        for name in CASES:
            kind, count = name.split("-")
            width = int(count)
            text = source(name)
            freq = Counter(re.findall(r"int (f[0-9]+)\(",text))
            self.assertEqual(set(freq.values()),{width})
            self.assertEqual(sum(freq.values()),2048 if kind=="short" else width)
            self.assertEqual("int, " in text, kind=="prefix")
            self.assertEqual(") const;" in text, kind=="const")


if __name__ == "__main__":
    unittest.main()
