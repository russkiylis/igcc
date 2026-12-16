#!/usr/bin/env python3
import json
from pathlib import Path
import unittest

from run import DEFAULT_MODES, MODES, check_commands
from score import compare
from verify import HISTORICAL_PCH

HERE = Path(__file__).resolve().parent


def fixture(name="qt-017"):
    return json.loads((HERE/"data"/(name+".json")).read_text())


class TestScore(unittest.TestCase):
    def test_direct(self):
        doc = fixture()
        result = compare(doc)
        self.assertEqual(result["steps"]["clean"]["wins"], 2)
        self.assertEqual(result["steps"]["local"]["wins"], 4)
        self.assertEqual(result["steps"]["private"]["wins"], 2)
        self.assertAlmostEqual(result["fresh"]["ratio"], 1.091, places=3)
        self.assertEqual(result["fresh"]["steps"], ["local", "spread", "private"])

    def test_cache_is_not_a_new_edit(self):
        result = compare(fixture("scale-first"))
        self.assertEqual(result["fresh"]["steps"], ["local", "spread", "private", "public"])
        result = compare(fixture("qt-first"))
        self.assertEqual(list(result["steps"]), ["local"])

    def test_no_indirect_result(self):
        self.assertEqual(DEFAULT_MODES, ("gcc", "igcc"))
        self.assertFalse(set(MODES) & set(HISTORICAL_PCH))
        with self.assertRaisesRegex(ValueError, "direct comparison"):
            compare(fixture("qt-both"))

    def test_command_line(self):
        direct = {"command": "g++ -std=c++20 -c a.cpp", "file": "/src/a.cpp"}
        check_commands([direct], 0)
        with self.assertRaisesRegex(RuntimeError, "Unity"):
            check_commands([direct], 4)
        for option in ("-x c++-header", "-include /dir/cmake_pch.hxx", "-include-pch a.pch", "a.gch"):
            with self.assertRaisesRegex(RuntimeError, "precompiled"):
                check_commands([dict(direct, command=direct["command"]+" "+option)], 0)

    def test_tampered(self):
        for field, value in (("pch_bytes", 23), ("observed", -1), ("objects", -1)):
            doc = fixture()
            row = next(r for r in doc["trials"][1]["samples"] if r["mode"] == "igcc")
            row[field] = value
            with self.assertRaises(ValueError):
                compare(doc)


if __name__ == "__main__":
    unittest.main()
