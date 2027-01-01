# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import combined as c
from boundary import Product
import counter
import eh_diagnose as diag
from test_counter import specimen


class Diagnose(TestCase):
    def test_closed_counts(self):
        data = specimen()
        blobs, original, trace, positions = data
        first, keep, plan, info = counter.derive(*data, fast_scan=True, drop_reads=True)
        self.assertEqual(first, 0)
        prod = Product(0, b"", b"private", b"deps", 1, {})
        context = c.digest(b"example")
        with TemporaryDirectory() as tmp, patch.dict(c.p.s.settings.SOURCES, A=c.digest(original)):
            root = Path(tmp)
            seal = c.save(root, "A", context, original, None, blobs, prod, blobs[1], prod)
            raw = c.canonical(dict(info, context=context, seal=seal))
            for path, blob in (("baseline.json", raw), ("counter.bin", positions),
                               ("witness.bin", trace), ("selector.bin", plan)):
                (root/path).write_bytes(blob)
            args = diag.fixture(root, c.digest(raw))
            self.assertEqual(keep, args[1])
            counts = diag.classify(*args, 1, 3)
            self.assertEqual(counts["counts"]["omitted"], 1)
            self.assertEqual(counts["counts"]["before_active"], 1)
            self.assertEqual(counts["focus"][3][:2], [0, 1])
            with self.assertRaises(ValueError):
                diag.classify(*args, 3, 4)
            with self.assertRaises(ValueError):
                diag.fixture(root, "0"*64)
            for name in ("counter.bin", "selector.bin", "witness.bin", "A/assembly.bin"):
                path = root/name
                contents = path.read_bytes()
                path.write_bytes(contents+b"!")
                with self.assertRaises(ValueError):
                    diag.fixture(root, c.digest(raw))
                path.write_bytes(contents)
