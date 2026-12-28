#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reject bad products and compare the commands actually emitted by CMake."""
from pathlib import Path
import unittest
from unittest.mock import patch

import verify_ar as v


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        self.data = v.read()
        self.members = self.data["members"]
        self.targets = list(self.data["products"][0]["objects"])

    def test_old_commands(self):
        line = ("cmd && /usr/bin/ar qc "+v.LIBRARY+" "+" ".join(self.members)
                +" && /usr/bin/ranlib "+v.LIBRARY+" && :")
        with patch.object(v.timing_ar, "query", return_value=line):
            self.assertEqual(v.timing_ar.settings(Path("."), self.targets, "gnu"), self.members)
            with self.assertRaises(ValueError):
                v.timing_ar.settings(Path("."), self.targets, "llvm")

    def test_missing_index(self):
        line = "/usr/bin/ar qc "+v.LIBRARY+" "+" ".join(self.members)+" && :"
        with patch.object(v.timing_ar, "query", return_value=line):
            with self.assertRaises(ValueError):
                v.timing_ar.settings(Path("."), self.targets, "gnu")

    def test_missing_archive(self):
        self.data["runs"][1]["steps"][4]["ninja"]["edges"]["archive"] = 0
        with self.assertRaises(ValueError):
            v.verify(self.data)

    def test_new_member(self):
        self.data["products"][2]["members"] = "4"*64
        with self.assertRaises(ValueError):
            v.verify(self.data)

    def test_other_flags(self):
        self.data["options"] = "0"*64
        with self.assertRaises(ValueError):
            v.verify(self.data)

    def test_container_difference(self):
        # Archive metadata may change even if the contents and program agree.
        for r in self.data["runs"]:
            if r["side"] == "llvm":
                r["steps"][3]["archive"] = "e"*64
        self.assertEqual(v.verify(self.data), 16)


if __name__ == "__main__":
    unittest.main()
