#!/usr/bin/env python3
"""Reject stale or ambiguous manual review coverage and malformed local patches."""
import gzip
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

import ledger
import source
import index


class Ledger(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)/"review"
        (self.dir/"data").mkdir(parents=True)
        (self.dir/"notes").mkdir()
        self.note = self.dir/"notes/test.tsv"
        (self.dir/"doc.md").write_text("verified\n")
        self.digest = sha256(b"fn").hexdigest()
        with gzip.open(self.dir/"data/definitions.tsv.gz", "wt") as f:
            f.write(f"gcc/test.cc\t3\t5\texample\t1\t{self.digest}\n")
            f.write(f"gcc/test.cc\t8\t10\texample\t0\t{self.digest}\n")
        self.header = "\t".join(ledger.HEADER) + "\n"
        self.row = f"gcc/test.cc\t3\t5\texample\t{self.digest}\tpartial\tnote\tdecision\tdoc.md\n"
        self.note.write_text(self.header+self.row)

    def test_overloads_and_partial(self):
        n, t, e = ledger.load(self.dir)
        self.assertEqual((len(n), t["gcc/test.cc"], e), (1, 2, 1))
        self.assertTrue(n[0].parse_error)
        self.assertIn("**0**", ledger.render(n, t, e))

    def test_corrupt_record(self):
        for edited in [self.row*2, self.row.replace(self.digest, "0"*64),
                       self.row.replace("\t3\t", "\t2\t"), self.row.replace("partial", "invalid"),
                       self.row.replace("doc.md", "missing.md"), self.row.replace("decision", "")]:
            self.note.write_text(self.header + edited)
            with self.assertRaises(ValueError):
                ledger.load(self.dir)

    def test_unpatch(self):
        diff = (b"--- a/file\n+++ b/file\n@@ -1,0 +2 @@\n+added\n"
                b"@@ -3,2 +3,0 @@\n-old\n-more\n@@ -6 +5,2 @@\n-x\n+y\n+z\n")
        self.assertEqual(source.reverse(b"p\nadded\nq\nr\ny\nz\n", diff), b"p\nq\nold\nmore\nr\nx\n")
        with self.assertRaises(ValueError):
            source.reverse(b"p\nchanged\nq\nr\ny\nz\n", diff)
        for path in source.BASE:
            with self.assertRaises(ValueError):
                source.original(path, b"foreign source\n")

    def test_checked_in_data(self):
        self.assertEqual(ledger.render(*ledger.load()), ledger.STATUS.read_text())

    def test_parameter_offsets(self):
        original = (b"void f (int a ATTRIBUTE_UNUSED,\n"
                    b"        int b ATTRIBUTE_UNUSED ) { int ATTRIBUTE_UNUSED x; }\n"
                    b"void g (int NOT_ATTRIBUTE_UNUSED, int ATTRIBUTE_UNUSED2) {}\n")
        view = index.parameter_view(original)
        self.assertEqual(len(view), len(original))
        self.assertEqual(view.index(b"{"), original.index(b"{"))
        self.assertEqual(view.count(b"\n"), original.count(b"\n"))
        self.assertEqual(view, original.replace(b"ATTRIBUTE_UNUSED", b" "*16, 2))


if __name__ == "__main__":
    unittest.main()
