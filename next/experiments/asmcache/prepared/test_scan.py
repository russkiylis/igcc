# SPDX-License-Identifier: GPL-3.0-or-later
"""The optimized search must emit exactly the same table or refuse the same input."""
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import prepare as p
import scan
from boundary import Product
from snapshot import inspect, save
from test_prepare import specimen


class Literal(TestCase):
    def test_boundaries(self):
        rng = Random(532)
        parts = [b".text", b" .text", b".text 2", b"\t.data", b"\t.previous", b".bss",
                 b".section .text.foo", b".pushsection .custom", b".popsection", b".textual",
                 b"\t.subsection 2", b"# .text", b" .text\r", b'\t.ascii ".text"', b".type",
                 b".section", b"\v.text", b"\t.text # note", b"", b".text\t"]
        for _ in range(400):
            data = b"\n".join(rng.choices(parts, k=40))
            cuts = sorted(rng.sample(range(1, len(data)), 38))
            base = SimpleNamespace(index=list(zip(cuts[::2], cuts[1::2])), assembly=data)
            candidates = set(rng.sample(range(1, len(base.index)), 11))
            self.assertEqual(scan.previous(base, candidates), p.s.previous_text(base, candidates))

    def test_select(self):
        b, src, trace = specimen()
        self.assertEqual(p.derive(b, src, trace), p.derive(b, src, trace, fast_scan=True))
        base = SimpleNamespace(assembly=b[1], index=inspect(b, src)[0])
        rows = p.s.trace.decode(trace)
        self.assertEqual(scan.select(rows, base), scan.reference(rows, base))
        for marker in (b".LC0:\n", b".LC0:\t \n", b".LC0:\t", b" .LC0:\n", b".LC0:\r\n",
                       b"abc.LC0:\n", b".LC1:\n", b".LC0:\n.LC0:\n"):
            alternative = b[1].split(b".LC0:")[0]+marker
            try:
                ref = p.s.settings.accounting(rows, alternative)
            except ValueError:
                with self.assertRaises(ValueError):
                    scan.accounting(rows, alternative)
            else:
                self.assertEqual(scan.accounting(rows, alternative), ref)

    def test_frame_marks(self):
        data = b".LC0:\n.LC123:\t\nfoo.LEHB1:\n.LEHE4:\n \t.LC77:\n.LEHB000:\n.LCF:\n"
        import re
        old = re.compile(rb"^\.LC[0-9]+:|^\.LEH[BE][0-9]+:", re.M)
        for a in range(len(data)):
            for b in range(a+1, len(data)+1):
                self.assertEqual(bool(old.search(data, a, b)),
                                 any(scan.line_start(data, m) for m in scan.MARK.finditer(data, a, b)))

    def test_measurement_and_rejection(self):
        blobs, src, trace = specimen()
        _, _, plan, info = p.derive(blobs, src, trace)
        with TemporaryDirectory() as name, patch.dict(p.s.settings.SOURCES, A=p.digest(src)):
            root = Path(name)
            context = p.digest(b"cfg")
            control = Product(0, b"", b"a", b"d", 0, {})
            seal = save(root, "A", context, src, None, blobs, control, blobs[1], control)
            doc = p.canonical(dict(baseline=dict(**info, seal=seal, context=context)))
            (root/"prepared.json").write_bytes(doc)
            (root/"witness.bin").write_bytes(trace)
            (root/"selector.bin").write_bytes(plan)
            output = scan.run(root, p.digest(doc), 2)
            self.assertEqual(output["frames"], 3)
            self.assertEqual(len(output["rows"]), 2)
            (root/"selector.bin").write_bytes(plan[:-1])
            with self.assertRaises(ValueError):
                scan.run(root, p.digest(doc), 1)
