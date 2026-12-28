#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tamper tests for the independent recheck of the stored results."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from verify_family import RESULTS, raw, verify_build, verify_guard, verify_serial
from verify_family import generate
from verify_creator import verify_group


def load(name):
    return json.loads(raw(RESULTS, name))


class Evidence(unittest.TestCase):
    def test_new_tree(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"gcc/cp").mkdir(parents=True)
            (root/"gcc/cp/parser.cc").write_text("other revision")
            with self.assertRaisesRegex(ValueError, "unexpected"):
                generate.generate(root, root)
            self.assertFalse((root/"parser.cc").exists())

    def test_objects(self):
        for field in ("obj", "deps", "stderr"):
            data = load("objects")
            data["rounds"][1]["family"]["units"][2][field] = "0"*64
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "serial mismatch"):
                verify_serial(data, "qt", 8)

    def test_broken_recovery(self):
        data = load("guard")
        row = data["profiles"]["-O0"][-1]
        for k in ("direct", "released", "candidate"):
            row[k]["obj"] = "a"*64
        with self.assertRaisesRegex(ValueError, "recovery"):
            verify_guard(data)

    def test_refusals(self):
        data = load("guard")
        data["negative"]["base-file"]["candidate"]["obj"] = "b"*64
        with self.assertRaisesRegex(ValueError, "refusal"):
            verify_guard(data)

    def test_wrong_outputs(self):
        for key in ("products", "extra", "binary", "result", "ns"):
            data = load("full9")
            side = data["rounds"][1]["family"]
            if key == "extra":
                side[key].pop("CMakeFiles/edit.dir/edit_autogen/mocs_compilation.cpp.o")
            elif key == "products":
                side[key]["channel00000.cpp"]["deps"] = "c"*64
            else:
                side[key] = False
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_build(data, 9, 8)

    def test_once_per_slot(self):
        for key, value in [("setup_ns", 0), ("setup_ns", 10**15), ("lane", 2), ("file", "stale.cpp")]:
            data = load("partial")
            data["rounds"][0]["family"]["events"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_build(data, 9, 2)

    def test_creator(self):
        for field in ("obj", "deps", "stderr"):
            data = load("lua")
            data["rounds"][0]["family"]["rows"][0][field] = "a"*64
            with self.assertRaisesRegex(ValueError, "products"):
                verify_group(data, "lua", 14, 2)
        data = load("lua")
        data["rounds"][1]["family"]["ns"] = 1
        with self.assertRaisesRegex(ValueError, "omitted work"):
            verify_group(data, "lua", 14, 2)

    def test_coverage(self):
        with self.assertRaisesRegex(ValueError, "workload size"):
            verify_build(load("partial"), 9, 8)


if __name__ == "__main__":
    unittest.main()
