#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise rejection of mismatched products, sample coverage and stale totals."""
from hashlib import sha256
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import audit
import broad
import recheck


class Reports(unittest.TestCase):
    def record(self, audited=True):
        digest = "a" * 64
        return dict(status=0, dep=digest, asm=digest, source=sha256(b"ok").hexdigest(),
                    diagnostics=[digest] * (3 if audited else 2), observed=[digest],
                    counts=dict.fromkeys(audit.NAMES, 0) if audited else {}, flags=[])

    def test_inputs_must_be_pinned(self):
        with TemporaryDirectory() as temp:
            cases = Path(temp) / "cases.gz"
            cases.write_bytes(gzip.compress(b"{}"))
            with self.assertRaises(ValueError):
                broad.load(cases)
            with self.assertRaises(ValueError):
                audit.corpus(None, cases)

    def test_overflow(self):
        row = self.record()
        counters = row["counts"]
        with self.assertRaises(ValueError):
            recheck.check_overflow(row)
        for name in ("gets", "puts", "visits"):
            counters[name] = 100
            counters["spilled_" + name] = 51
        recheck.check_overflow(row)
        for name in ("gets", "puts", "visits"):
            counters["spilled_" + name] = 50
            with self.assertRaises(ValueError):
                recheck.check_overflow(row)
            counters["spilled_" + name] = 51
        row["status"] = 1
        with self.assertRaises(ValueError):
            recheck.check_overflow(row)

    def test_chunks(self):
        rows = dict(first=self.record(), last=self.record(False))
        cases = [(8, ("first", b"ok", [])), (9, ("last", b"ok", []))]
        self.assertEqual(broad.stats(rows, cases, 8), dict(compiled=2, audited=1, exact=2))
        with self.assertRaises(ValueError):
            broad.stats(rows, cases, 1)
        with self.assertRaises(ValueError):
            broad.stats(rows, cases[1:], 8)
        rows["last"]["diagnostics"][1] = "b" * 64
        with self.assertRaises(ValueError):
            broad.stats(rows, cases, 8)
        rows["last"]["observed"].append("b" * 64)
        self.assertEqual(broad.stats(rows, cases, 8)["variant"], 1)
        rows["first"] = dict(error="compile failed", source=sha256(b"ok").hexdigest())
        self.assertEqual(broad.stats(rows, cases, 8)["failed"], 1)

    def test_audit_totals(self):
        def group(name):
            return dict(results={name: self.record()}, counts=dict.fromkeys(audit.NAMES, 0),
                        stats=dict(exact=1, compiled=1))
        data = dict(images=[c * 64 for c in "abc"], gnu=group("a"), stress=group("b"),
                    qt=group("c"))
        manifest = dict(hashes={"c.cc": sha256(b"ok").hexdigest()})
        with (patch.object(audit, "corpus", return_value={"a": (b"ok", [])}),
              patch.object(audit, "stress", return_value={"b": (b"ok", [])}),
              patch.object(audit.qt, "CASES", {"c": "c.cc"}),
              patch.object(audit.qt, "MANIFEST", manifest)):
            recheck.verify(data, None)
            data["gnu"]["counts"]["gets"] = 1
            with self.assertRaises(ValueError):
                recheck.verify(data, None)
            data["gnu"]["results"]["a"]["counts"]["gets"] = 1
            recheck.verify(data, None)
            data["gnu"]["results"]["a"]["counts"]["hits"] = 2
            data["gnu"]["counts"]["hits"] = 2
            with self.assertRaises(ValueError):
                recheck.verify(data, None)


if __name__ == "__main__":
    unittest.main()
