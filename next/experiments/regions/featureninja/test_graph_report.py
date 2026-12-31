#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Report invariants without a compiler or a build directory."""
from copy import deepcopy
import gzip
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import verify_graph as v


def hashed(s):
    return sha256(s.encode()).hexdigest()


def fixture():
    fixture = Path(__file__).resolve().parents[1]/"featurewide/mac.json.gz"
    with gzip.open(fixture) as f:
        names = sorted(set(json.load(f)["rows"]) | {v.MOC})
    doc = dict(format=1, jobs=12, commands=hashed("commands"), launcher=hashed("exe"), steps=[])
    for stage in v.STAGES:
        cached = stage == "batch"
        edited = stage in ("gcc", "batch")
        tag = str(edited)
        objects = {n: [hashed(n+tag if n in v.CHANGED else n), hashed(n+".d")] for n in names}
        row = dict(stage=stage, setup_ns=2, ninja_ns=6 if cached else 14,
                   total_ns=8 if cached else 16, lookup_ns=1 if cached else 0, edges=47, link_deps=1,
                   hits=41 if cached else 0, compiled=6 if cached else 47, noop=True, count=1,
                   products=objects, deps=hashed("graph"), members=v.MEMBERS,
                   archive=hashed("ar"+tag), app=hashed("elf"+tag))
        doc["steps"].append(row)
    return doc


class GraphReport(unittest.TestCase):
    def setUp(self):
        self.doc = fixture()

    def test_graph(self):
        self.assertEqual(v.validate(self.doc)["speedup"], 2)
        with TemporaryDirectory() as folder:
            path = Path(folder)/"ninja.json"
            path.write_text(json.dumps(self.doc))
            self.assertEqual(v.check(path), v.validate(self.doc))
            path.write_text('{"jobs":12,'+path.read_text()[1:])
            with self.assertRaises(ValueError):
                v.check(path)
            path.write_bytes(b" "*(v.LIMIT+1))
            with self.assertRaises(ValueError):
                v.check(path)

    def test_counts_and_clock(self):
        for key, wrong in dict(noop=1, edges=46, link_deps=0, hits=40, compiled=7, count=True,
                               total_ns=6, setup_ns=-1, lookup_ns=3, stage="gcc",
                               ninja_ns=6.0, other=0).items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                bad = deepcopy(self.doc)
                bad["steps"][-1][key] = wrong
                v.validate(bad)

    def test_optional_link_rule(self):
        for row in self.doc["steps"]:
            row["link_deps"] = 0
        self.assertEqual(v.validate(self.doc)["link_deps"], 0)
        for row in self.doc["steps"]:
            row["link_deps"] = 2
        with self.assertRaises(ValueError):
            v.validate(self.doc)

    def test_link_graph_and_rewind(self):
        for k in v.DIGESTS:
            for i in range(4):
                with self.subTest(key=k, step=i), self.assertRaises(ValueError):
                    bad = deepcopy(self.doc)
                    bad["steps"][i][k] = hashed("drift")
                    v.validate(bad)
        for k in ("archive", "app", "products"):
            with self.subTest(key=k), self.assertRaises(ValueError):
                bad = deepcopy(self.doc)
                for i in (1, 3):
                    bad["steps"][i][k] = bad["steps"][0][k]
                v.validate(bad)

    def test_disallow_relabel_and_changed_deps(self):
        for idx in (0, 1):
            with self.subTest(index=idx), self.assertRaises(ValueError):
                bad = deepcopy(self.doc)
                for i in (1, 3):
                    bad["steps"][i]["products"][v.MOC][idx] = hashed("other")
                v.validate(bad)
        for row in self.doc["steps"]:
            row["products"]["renamed.cpp"] = row["products"].pop(v.MOC)
        with self.assertRaises(ValueError):
            v.validate(self.doc)


if __name__ == "__main__":
    unittest.main()
