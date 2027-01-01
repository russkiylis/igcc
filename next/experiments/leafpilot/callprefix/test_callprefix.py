#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check DF generation, audit records and restoration of temporarily omitted definitions."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main, skipUnless
import json
import os
import shutil
import subprocess

import generate as recipe
import large

ROOT = os.environ.get("PILOT2_GCC_SOURCE") or os.environ.get("GCC16_SOURCE")
CXX = os.environ.get("CXX", "c++")


class Unit(TestCase):
    @skipUnless(shutil.which(CXX), "a C++17 compiler is required")
    def test_model(self):
        with TemporaryDirectory() as temp:
            exe = Path(temp) / "model"
            flags = ["-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror"]
            if os.environ.get("PILOT_SANITIZE") == "1":
                flags += ["-fsanitize=address,undefined", "-fno-omit-frame-pointer"]
            subprocess.run([CXX, *flags, recipe.HERE / "model.cc", "-o", exe], check=True)
            result = subprocess.check_output([exe])
            self.assertEqual(result, b"checked 20000 register masks\n")

    def test_markers(self):
        marker = b"igcc-callprefix-audit 17 15 12 9 3 8 4\n"
        self.assertEqual(large.counters(marker + b"abc")[0], b"abc")
        for bad in (b"", marker * 2, marker.replace(b"9 3", b"9 4"),
                    marker.replace(b" 4\n", b" 2\n"), marker.replace(b"15", b"7")):
            with self.assertRaises(ValueError):
                large.counters(bad)

    def test_measurements(self):
        root = recipe.HERE / "measurements"
        cases = json.loads((root / "check.json").read_text())
        full = json.loads((root / "large.json").read_text())
        self.assertEqual(cases["images"]["0"], full["images"]["base"])
        self.assertEqual(cases["images"]["audit"], full["images"]["audit"])
        self.assertEqual(full["input"], large.SETTINGS)
        for key in large.FIELDS:
            self.assertEqual(sum(row["audit"][key] for row in cases["cases"]), cases["totals"][key])
        self.assertEqual(full["audit"]["matched"], full["audit"]["unchanged"] + full["audit"]["changed"])
        self.assertGreater(full["audit"]["restored"], full["audit"]["changed"])

    def test_unknown(self):
        with self.assertRaises(ValueError):
            recipe.transform("", "unexpected")
        with self.assertRaises(ValueError):
            recipe.transform("", "trial")


@skipUnless(ROOT, "set GCC16_SOURCE to the GCC 16.2 tree")
class Sources(TestCase):
    def test_modes(self):
        root = Path(ROOT).resolve()
        for mode in recipe.MODES:
            src = recipe.render(root, mode)
            self.assertEqual("IGCC_TEST_CALLPREFIX" in src, mode == "paired")
            self.assertEqual("igcc-callprefix-audit" in src, mode == "audit")
            if mode == "base":
                self.assertEqual(src.split("\n", 1)[1], (root / "gcc/df-scan.cc").read_text())
                continue
            self.assertIn("!CHECKING_P && !GATHER_STATISTICS && !flag_checking", src)
            self.assertIn("!abort_if_fail && !dump_file && CALL_P (insn)", src)
            i = src.index("  if (igcc_prefix && igcc_prefix->count")
            self.assertLess(src.index("igcc_materialize_defs (collection_rec", i),
                            src.index("df_canonize_collection_rec (collection_rec);", i))


if __name__ == "__main__":
    main()
