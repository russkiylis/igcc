#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the class lookup overload, synthetic inputs and benchmark mode."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from generate import SIG, early, render_pair
from run import BINDING
from paired import verify

ROOT = Path(__file__).resolve().parent


class ClassBinding(unittest.TestCase):
    def test_pin(self):
        with self.assertRaises(ValueError):
            render_pair(b"other", "name-lookup.cc")

    @unittest.skipUnless(os.environ.get("GCC16_SOURCE"), "requires a local GCC 16.2 tree")
    def test_overload(self):
        path = Path(os.environ["GCC16_SOURCE"])/early.UNIT
        data = path.read_bytes()
        text = render_pair(data, path)
        self.assertEqual(text.count(SIG),1)
        self.assertEqual(text.count('getenv ("IGCC_TEST_EARLYTYPES")'),1)
        self.assertEqual(text.count("igcc-earlytypes-mode="),1)
        self.assertIn(early.TRIAL, text)
        self.assertIn(early.ANCHOR, text)
        self.assertIn("igcc_normal_binding (tree name, cp_binding_level *scope)", text)
        self.assertIn("igcc_leaf_binding (tree name, cp_binding_level *scope)", text)
        self.assertNotIn("IGCC_TEST_PARMTAIL",text)
        pos = "get_class_binding (tree klass, tree name, bool want_type"
        self.assertEqual(text[text.index(pos):text.index("/* Return the BINDING (if any) for NAME in SCOPE")],
                         data.decode()[data.decode().index(pos):data.decode().index("/* Return the BINDING (if any) for NAME in SCOPE")])

    def test_inputs(self):
        code = ("import scale,json,hashlib\n"
                "print(json.dumps({n:hashlib.sha256(scale.source(n).encode()).hexdigest() for n in scale.CASES}))")
        reference = subprocess.check_output([sys.executable, "-B", "-c", code], cwd=ROOT.parent/"earlytypes")
        actual = {n:sha256(BINDING.source(n).encode()).hexdigest() for n in BINDING.cases}
        self.assertEqual(actual, json.loads(reference))

    def test_results(self):
        report = json.loads((ROOT/"results/mac-smoke.json").read_bytes())
        stats = verify(report, BINDING)
        self.assertEqual(stats["qt"]["wall"]["pairs"],6)
        self.assertFalse(report["negative"])
        with self.assertRaisesRegex(ValueError, "wrong experiment"):
            verify(report)
        report["blocks"][0]["order"] = [0,1,0,1]
        with self.assertRaisesRegex(ValueError, "order"):
            verify(report, BINDING)


if __name__ == "__main__":
    unittest.main()
