#!/usr/bin/env python3
"""Regression coverage for the distinct cache-hit report."""
import json
from pathlib import Path
import unittest

from reuse import summary

BASE = Path(__file__).resolve().parents[2]/"releases/0.4.0"


def source(arch="amd64"):
    return json.loads((BASE/arch/"qt-warm040.json").read_text())


def item(doc, step, mode="igcc"):
    test = next(c for c in doc["trials"] if c["step"] == step)
    return next(row for row in test["samples"] if row["mode"] == mode)


class CacheRoundTrip(unittest.TestCase):
    def test_all_verified_samples(self):
        for arch in ("amd64", "arm64"):
            steps = summary(source(arch))["steps"]
            self.assertEqual(steps["undo"]["igcc"]["direct_cache_hit"], 4)
            for mode in ("igcc", "gcc-cache"):
                self.assertEqual(steps["warm"][mode]["direct_cache_hit"], 72)
                self.assertEqual(steps["local"][mode]["cache_miss"], 4)
                self.assertEqual(steps["idle"][mode]["objects"], 0)
                self.assertIsNone(steps["idle"][mode]["link_ms"])

    def test_changed_cached_bytes(self):
        for step in ("undo", "warm", "idle"):
            doc = source()
            item(doc, step)["object_bytes"]["main.cpp.o"] = "e"*64
            with self.assertRaisesRegex(ValueError, "restore"):
                summary(doc)

    def test_cold_or_duplicate_edit(self):
        doc = source()
        item(doc, "local")["object_bytes"] = item(doc,"clean")["object_bytes"]
        with self.assertRaisesRegex(ValueError, "change alone"):
            summary(doc)
        doc = source()
        edits = [s for c in doc["trials"] if c["step"]=="local" for s in c["samples"] if s["mode"]=="igcc"]
        edits[1]["object_bytes"] = edits[0]["object_bytes"]
        with self.assertRaisesRegex(ValueError, "reused edit"):
            summary(doc)

    def test_misleading_counter_or_identity(self):
        doc = source()
        item(doc, "warm", "gcc-cache")["cache_delta"]["cache_miss"] = 1
        with self.assertRaisesRegex(ValueError, "cache state"):
            summary(doc)
        doc = source()
        doc["modes"]["gcc"]["options"].append("-DCMAKE_CXX_COMPILER_LAUNCHER=ccache")
        with self.assertRaisesRegex(ValueError, "launcher"):
            summary(doc)
        doc = source()
        del item(doc, "undo")["object_bytes"]
        with self.assertRaisesRegex(ValueError, "missing object bytes"):
            summary(doc)


if __name__ == "__main__":
    unittest.main()
