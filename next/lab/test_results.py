#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Negative controls for reported timings and cross-compiler comparisons."""
import io
import json
from contextlib import redirect_stdout
import unittest

from verify_lab import group, load, profile
from verify_app import application, ORDER


class Tests(unittest.TestCase):
    def test_object_group(self):
        doc = json.loads(load("creator"))["samples"]["sdk"]
        with redirect_stdout(io.StringIO()):
            group(doc, "nested", 17)
        for key in ("deps", "obj", "stderr", "size", "status"):
            sample = json.loads(load("creator"))["samples"]["sdk"]
            row = sample["pairs"][1]["shared"]["rows"][-1]
            row[key] = row[key]+1 if isinstance(row[key], int) else "e"*64
            with self.subTest(key=key), self.assertRaises(ValueError):
                group(sample, "nested", 17)

    def test_balanced_timing(self):
        for op in ("missing", "position", "reuse", "time", "pch", "link", "header", "archive"):
            doc = json.loads(load("app"))
            final = doc["pairs"][-1]
            live = final["shared"]
            if op == "missing":
                del final["release"]
            elif op == "position":
                final["order"].reverse()
            elif op == "reuse":
                live["events"][-1]["target"] = live["events"][0]["target"]
            elif op == "time":
                live["ns"] = max(r["ns"] for r in live["events"])
            elif op == "pch":
                doc["pch"] = True
            elif op == "link":
                live["binary"] = "b"*64
            elif op == "header":
                next(iter(live["objects"].values()))["deps"] = "a"*64
            elif op == "archive":
                live["archives"]["lib/qtcreator/libsdktoolLib.a"] = "c"*64
            with self.subTest(op=op), redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
                application(doc, ORDER, {name: "gcc16" for name in doc["variants"]})

    def test_groups(self):
        scan = json.loads(load("creator"))["scan"]
        scan["potential_repeats"] += 1
        with self.assertRaises(ValueError):
            profile(scan)


if __name__ == "__main__":
    unittest.main()
