# SPDX-License-Identifier: GPL-3.0-or-later
"""Private consistency and tamper checks on a tiny synthetic snapshot."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import combined
import publish as pub
from prepare import canonical, digest
from test_prepare import specimen
from test_report import data
from snapshot import save
from boundary import Product


class Evidence(TestCase):
    def setUp(self):
        private = TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.root = Path(private.name).resolve()
        self.doc = data()
        self.doc["engine_and_plugin_ns"] = self.doc.pop("plugin_ns")
        self.doc["fixture_ns"] = 1
        self.doc["source"] = digest(combined.generate())
        self.doc["parser"] = dict(tokens=20, dirs=1, hits=2, misses=5, path_bytes=12, parent_kib=400, parse_ns=1)
        self.doc["engine"] = dict(cc1plus="1"*64, target="x86_64-linux-gnu")
        a = self.doc["baseline"]
        a["traced"] = self.doc["engine"]
        blobs, src, witness = specimen()
        self.sources = dict(A=src, B=b"B", C=b"C")
        _, _, plan, info = combined.p.derive(blobs, src, witness)
        a.update(info)
        control = Product(0, b"", b"first", b"dependencies", 1, {})
        a["receipt"] = control.signatures()
        a["seal"] = save(self.root, "A", a["context"], src, None, blobs, control, blobs[1], control)
        for row in self.doc["rows"]:
            row.update(through=1, gaps=2, retained=1, skipped=1)
            row["receipt"].update(deps=a["receipt"]["deps"], asm=digest(str(row["edits"]).encode()))
        for name, content in (("baseline.json", canonical(a)), ("selector.bin", plan), ("witness.bin", witness)):
            (self.root/name).write_bytes(content)

    def checked(self, doc):
        def predict(spans, original, source):
            return 1, [1]*(1 if source == b"B" else 2)
        with patch.object(combined.p.probe, "predict", predict):
            return pub.verify(self.root, doc, self.sources, "1"*64)

    def test_export_numbers_only(self):
        def visit(data):
            if isinstance(data, dict):
                for v in data.values():
                    visit(v)
            elif isinstance(data, list):
                for v in data:
                    visit(v)
            else:
                self.assertIs(type(data), int)
        result = self.checked(self.doc)
        self.assertEqual((result["candidate_ns"], result["controls"], result["frames"]), (59, 3, 3))
        visit(result)

    def test_drift(self):
        for key in ("source", "wall_ns", "engine"):
            doc = deepcopy(self.doc)
            doc[key] = 60 if key == "wall_ns" else "a"*64
            with self.assertRaises(ValueError):
                self.checked(doc)
        for key in ("asm", "deps"):
            doc = deepcopy(self.doc)
            doc["rows"][0]["receipt"][key] = doc["rows"][1]["receipt"]["asm"]
            with self.assertRaises(ValueError):
                self.checked(doc)
        for name in ("baseline.json", "selector.bin", "witness.bin", "A/assembly.bin", "A/state.bin"):
            path = self.root/name
            original = path.read_bytes()
            path.write_bytes(original[:-1]+bytes([original[-1]^1]))
            with self.assertRaises(ValueError):
                self.checked(self.doc)
            path.write_bytes(original)

    def test_repeat_agreement(self):
        doc = deepcopy(self.doc)
        doc["rows"][1]["prep_ns"] += 1
        pub.consistent(self.doc, doc)
        doc["rows"][1]["receipt"]["obj"] = "f"*64
        with self.assertRaises(ValueError):
            pub.consistent(self.doc, doc)
