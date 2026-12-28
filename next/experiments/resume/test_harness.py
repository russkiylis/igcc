#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Small offline checks. No compiler, Qt installation or network required."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import verify
from build_test import phases, stable_inputs
from cases import cpp
from driver import Product
from generate import generate
from launch import identity
from screen import order, stats


class Harness(unittest.TestCase):
    def test_arguments_are_separate(self):
        seen = {identity(cwd, args) for cwd in ("/a", "/b")
                for args in (["x", "-Dk=1", "b"], ["x", "-Dk=1 b"], ["x", "b", "-Dk=1"])}
        self.assertEqual(len(seen), 6)

    def test_fixture_snapshot(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            job, version = cpp(root)
            job.write(version(0))
            path = root/"header.hpp"
            path.write_bytes(b"one")
            initial = stable_inputs(root, job.source, job.cut)
            job.write(version(10))
            self.assertEqual(stable_inputs(root, job.source, job.cut), initial)
            saved = path.stat()
            path.write_bytes(b"two")
            os.utime(path, ns=(saved.st_atime_ns, saved.st_mtime_ns))
            self.assertNotEqual(stable_inputs(root, job.source, job.cut), initial)
            v = stable_inputs(root, job.source, job.cut)
            (root/"shadow.hpp").write_bytes(b"")
            self.assertNotEqual(stable_inputs(root, job.source, job.cut), v)
            (root/"shadow.hpp").unlink()
            job.write(b" " + version(10))
            self.assertNotEqual(stable_inputs(root, job.source, job.cut), v)
            (root/"sub").mkdir()
            with self.assertRaises(ValueError):
                stable_inputs(root, job.source, job.cut)

    def test_signatures(self):
        a = Product(0, b"", b"object", b"dep", 10, {})
        a.success()
        a.check(Product(0, b"", b"object", b"dep", 1, {}))
        for field, value in (("status", 1), ("diagnostics", b"!"), ("obj", None), ("deps", b"other")):
            b = Product(**(vars(a) | {field: value}))
            with self.subTest(field=field), self.assertRaises(ValueError):
                a.check(b)
        with self.assertRaises(ValueError):
            Product(1, b"", b"stale", b"dep", 2, {}).success()

    def test_cold_not_in_edits(self):
        data = {"setup_ns": 120, "runs": [
            {"direct": {"ns": a}, "resume": {"ns": b}} for a, b in [(110, 70), (32, 5), (40, 7)]]}
        self.assertEqual(stats(data), {"original_ns": 110, "first_ns": 190, "direct_ns": 36,
                                       "warm_ns": 6, "ratio": 6.0, "wins": 2, "sequence": 0.901})
        self.assertEqual(order(1), list(reversed(order(2))))
        self.assertEqual(phases(2), ["initial", "idle", "local", "local", "private", "local", "undo", "idle"])

    def test_reject_altered_results(self):
        for field, value in [("ns", False), ("obj", "0"*64), ("dependency_hash", "1"*64),
                             ("dependencies", 1), ("result", "0")]:
            experiment = verify.load(verify.RESULTS/"cmake.json.gz")
            experiment["steps"][2]["resume"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify.verify_build(experiment)
        experiment = verify.load(verify.RESULTS/"cmake.json.gz")
        next(s for s in experiment["steps"] if s["action"] == "private")["events"] = []
        with self.assertRaisesRegex(ValueError, "invalidation"):
            verify.verify_build(experiment)
        matrix = verify.load(verify.RESULTS/"matrix.json.gz")
        matrix["dialects"].pop()
        with self.assertRaisesRegex(ValueError, "dialects"):
            verify.verify_matrix(matrix)

    def test_wrong_source(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"gcc/cp").mkdir(parents=True)
            (root/"gcc/cp/parser.cc").write_text("wrong source")
            with self.assertRaisesRegex(ValueError, "unexpected source"):
                generate(root, root, "resume")
            self.assertFalse((root/"parser.cc").exists())


if __name__ == "__main__":
    unittest.main()
