#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
from pathlib import Path
import unittest

from generate import render
from observe import parse, summary


class ScopeWalk(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("GCC16_SOURCE"), "requires GCC 16.2 source tree")
    def test_source(self):
        raw = (Path(os.environ["GCC16_SOURCE"])/"gcc/cp/name-lookup.cc").read_bytes()
        self.assertEqual(render(raw, True), raw.decode())
        out = render(raw)
        for key in ("leave","push","pop"):
            self.assertEqual(out.count("igcc_scopes."+key+".add("), 1)
        self.assertEqual(out.count("++igcc_depth"), 3)
        self.assertEqual(out.count("save_template_parm = b;"), raw.count(b"save_template_parm = b;"))

    def test_refusals(self):
        with self.assertRaises(ValueError):
            render(b"other")
        record = "leave 9 10 3 2 6 7 5000".split()
        with self.assertRaises(ValueError):
            parse([record, record])
        with self.assertRaises(ValueError):
            parse([record])

    def test_sums(self):
        data = json.loads(Path(__file__).with_name("mac.json").read_text())
        repeat = json.loads(Path(__file__).with_name("repeat.json").read_text())
        self.assertAlmostEqual(summary(repeat)["leave"]["share"], 0.000640372)
        for name, row in data["units"].items():
            for key in row["counts"]:
                first = row["counts"][key]
                second = repeat["units"][name]["counts"][key]
                self.assertEqual(first, {**second, "elapsed": first["elapsed"]})
        s = summary(data)
        self.assertEqual(s["leave"]["calls"], 434061)
        self.assertEqual(s["leave"]["steps"], 826894)
        self.assertAlmostEqual(s["leave"]["share"], 0.000559705)
        for k in ("push","pop"):
            self.assertEqual((s[k]["calls"],s[k]["one"],s[k]["max"]), (45,45,1))
        data["units"]["node"]["counts"]["push"]["steps"] += 1
        with self.assertRaises(ValueError):
            summary(data)


if __name__ == "__main__":
    unittest.main()
