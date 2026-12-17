#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check experiment identity and the distinction between fresh work and cache hits."""
import json
import unittest

import three


class CompilerComparison(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((three.DATA / "ryzen.json").read_text())

    def run_check(self):
        return three.summarize(self.data, "ryzen")

    def test_combined_fresh_time(self):
        rows = self.run_check()
        self.assertEqual(tuple(rows), (*three.STEPS, "fresh"))
        for name in three.MODES:
            self.assertAlmostEqual(rows["fresh"][name]["ms"],
                                   sum(rows[s][name]["ms"] for s in ("local", "spread", "private", "public")))
        self.assertAlmostEqual(three.saving(rows["fresh"]), 21.77, places=2)

    def test_wrong_compiler(self):
        self.data["modes"]["clang"]["compiler_id"] = "GNU"
        with self.assertRaisesRegex(ValueError, "identity"):
            self.run_check()

    def test_wrong_driver_path(self):
        self.data["modes"]["clang"]["options"].append("-DCMAKE_CXX_COMPILER=/usr/bin/g++")
        with self.assertRaisesRegex(ValueError, "CMake configuration"):
            self.run_check()

    def test_wrong_workload(self):
        with self.assertRaisesRegex(ValueError, "different experiment"):
            three.summarize(self.data, "ryzen-release")
        self.data["tools"]["qcustomplot.h"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "header"):
            self.run_check()

    def test_cached_output(self):
        first = self.data["trials"][1]
        sample = next(r for r in first["samples"] if r["mode"] == "igcc")
        sample["cache_delta"].update(direct_cache_hit=1, cache_miss=0)
        with self.assertRaisesRegex(ValueError, "cache state"):
            self.run_check()

    def test_link_and_output(self):
        self.data["modes"]["clang"]["elf_mold"] = False
        with self.assertRaisesRegex(ValueError, "mold"):
            self.run_check()
        self.data["modes"]["clang"]["elf_mold"] = True
        self.data["trials"][-1]["samples"][-1]["observed"] += 1
        with self.assertRaisesRegex(ValueError, "wrong output"):
            self.run_check()

    def test_reject_partial_series(self):
        self.data["trials"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.run_check()


if __name__ == "__main__":
    unittest.main()
