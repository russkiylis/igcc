#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the trace grammar, the stored comparisons, and optionally the local build."""
from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check import HERE, digest, events, gate, history, need, parse
from strict import KEY


def load(name):
    return json.loads((HERE / (name + ".json")).read_bytes())


class Trace(unittest.TestCase):
    def setUp(self):
        self.row = b"d 11 22 " + KEY + b"\n"
        self.good = b"features 1\n" + self.row + b"end 1\n"

    def test_origin(self):
        self.assertIsNone(history(parse(self.good), KEY, (11, 22)))
        for wrong in ((11,23), (12,22), (0,0)):
            self.assertEqual(history(parse(self.good), KEY, wrong), "definition-history")
        self.assertEqual(history(parse(self.good), gate.KEYS[1], (11,22)), "definition-history")

    def test_history(self):
        for k in (b"d", b"u", b"n", b"x"):
            data = self.good.replace(b"end 1", k + self.row[1:] + b"end 2")
            self.assertEqual(events(parse(data), KEY), "d" + k.decode())
            self.assertIsNotNone(history(parse(data), KEY, (11,22)))

    def test_incomplete(self):
        for bad in (self.good[:-1], self.good[:-3], self.good+b"\n", self.good+self.good,
                    self.good.replace(b"end 1", b"end 0"), self.good.replace(b"d 11", b"x 11-"),
                    self.good.replace(b"d 11", b"r 11"), self.good.replace(KEY,b"QT_THREADSAFE"),
                    self.good.replace(KEY,b"QT_FEATURE_"), self.good.replace(KEY,b"QT_FEATURE_x\r"),
                    b"features 1\nend 0\n"):
            with self.assertRaises(ValueError):
                parse(bad)


class Results(unittest.TestCase):
    def test_provenance(self):
        images = load("small")["images"]
        self.assertNotEqual(images["base"], images["trace"])
        self.assertEqual(images["base"], load("../features/report")["images"]["base"])
        for name in ("small", "real", "edit"):
            data = load(name)
            self.assertEqual(data["images"], images)
            self.assertEqual(data["format"], 1)
            self.assertNotIn("/", json.dumps(data))
            self.assertEqual(data["gate"], digest((HERE.parent/"features/gate.py").read_bytes()))
            self.assertEqual(set(data["scripts"]), {name+".py", "check.py", "generate.py", "feature.inc"})
            for path, sha in data["scripts"].items():
                self.assertEqual(digest((HERE / path).read_bytes()), sha)

    def test_small(self):
        rows = load("small")["results"]
        prior = load("../features/strict")["cases"]
        extra = {"ordinary", "repeated-use", "defined-expr", "ifndef", "stack", "prior-test", "inactive"}
        self.assertEqual(set(rows), set(prior) | extra)
        for name, old in prior.items():
            for key, val in old.items():
                self.assertEqual(rows[name][key], val, (name, key))
        admitted = {"unused", "unused-g0", "unused-g2", "inactive"}
        self.assertEqual({n for n, row in rows.items() if row["decision"] == "candidate"}, admitted)
        for name in admitted:
            self.assertTrue(rows[name]["equivalent"])
        reads = {"ordinary", "pasted", "condition", "defined", "defined-expr", "ifndef", "repeated-use"}
        for name, row in rows.items():
            expected = {"stack":"dxx", "prior-test":"nd", "twice":"dd", "undef":"dx", "redefined":"dd"}
            before = "du" if name in reads else expected.get(name,"d")
            self.assertEqual(row["before"], before, name)
            self.assertEqual(row["after"], "du" if name == "optional" else before, name)
            if name in reads or name == "prior-test":
                self.assertEqual(row["decision"], "observed")
        self.assertEqual(rows["stack"]["decision"], "definition-history")
        for name in ("ordinary", "repeated-use", "pasted", "condition", "debug", "optional"):
            self.assertFalse(rows[name]["assembly_equal"])
        for name in ("defined", "defined-expr", "ifndef", "prior-test", "stack"):
            self.assertTrue(rows[name]["equivalent"])

    def test_real(self):
        result = load("real")["results"]
        previous = load("../features/contrast")
        inventory = load("../features/report")["units"]
        self.assertEqual(result["header"], previous["header"])
        self.assertEqual(set(result["units"]), set(previous["units"]))
        hits = 0
        for name, unit in result["units"].items():
            old = previous["units"][name]
            self.assertEqual(unit["source"], old["source"])
            self.assertEqual(set(unit["edits"]), set(old["edits"]))
            for field in ("visible", "observed", "repeated"):
                self.assertEqual(unit["counts"][field], len(inventory[name][field]))
                self.assertEqual(unit["counts"][field + "_difference"], 0)
            self.assertEqual(unit["counts"]["prior_absence"], 0)
            self.assertEqual(unit["counts"]["mutated"], 0)
            self.assertEqual(unit["counts"]["no_other_event"], 80 if name == "imagecontainer.cpp" else 61)
            for key, row in unit["edits"].items():
                match = old["edits"][key]
                for field, value in match.items():
                    if field != "definitions":
                        self.assertEqual(row[field], value)
                self.assertEqual(row["before"].count("d"), match["definitions"])
                self.assertEqual("u" in row["before"], key in inventory[name]["observed"])
                self.assertEqual(row["before"], "ddu" if name == "imagecontainer.cpp" else "d")
                self.assertEqual(row["after"], row["before"])
                if row["decision"] == "candidate":
                    hits += 1
                    self.assertEqual((row["before"], row["after"]), ("d", "d"))
                    self.assertTrue(row["equivalent"])
        self.assertEqual(hits, 12)

    def test_edit(self):
        result = load("edit")["results"]
        real = load("real")["results"]
        self.assertEqual(result["switch"], "permissions")
        self.assertEqual(result["evidence"], digest((HERE/"real.json").read_bytes()))
        first, second = result["passes"]
        self.assertEqual(first["header"][0], real["header"])
        self.assertNotEqual(*first["header"])
        self.assertEqual(first["header"], second["header"][::-1])
        self.assertEqual(first["order"], ["base", "trial"])
        self.assertEqual(second["order"], ["trial", "base"])
        self.assertEqual(first["sources"], second["sources"][::-1])
        self.assertCountEqual(first["sources"], list(real["units"]))
        stages = ("lookup_ns", "restore_ns", "rebuild_ns", "store_ns")
        for sample in (first, second):
            rows = sample["rows"]
            self.assertEqual(set(rows), set(real["units"]))
            for name, row in rows.items():
                known = real["units"][name]["edits"]["permissions"]
                trial = row["trial"]
                self.assertEqual(trial["decision"], known["decision"])
                self.assertEqual(row["admitted"], known["equivalent"])
                self.assertEqual(row["base_result"], row["trial_result"])
                self.assertEqual(row["before"][1], row["base_result"][1])
                self.assertEqual(row["before"][0] == row["base_result"][0], row["admitted"])
                for key in ("before", "base_result"):
                    self.assertEqual(len(row[key]), 2)
                    for sha in row[key]:
                        self.assertRegex(sha, "^[0-9a-f]{64}$")
                for mode in ("compile_ns", "store_ns", "base_ns"):
                    self.assertGreater(row[mode], 0)
                self.assertEqual(sum(trial[k] for k in stages), trial["total_ns"])
                self.assertGreater(trial["lookup_ns"], 0)
                for field in ("restore_ns", "rebuild_ns", "store_ns"):
                    self.assertGreaterEqual(trial[field], 0)
                    self.assertEqual(bool(trial[field]), (field == "restore_ns") == row["admitted"])
            for field in (*stages, "total_ns"):
                self.assertEqual(sample["totals"][field], sum(r["trial"][field] for r in rows.values()))
            self.assertEqual(sample["totals"]["base_ns"], sum(r["base_ns"] for r in rows.values()))
        for name, start in first["rows"].items():
            end = second["rows"][name]
            self.assertEqual(start["before"], end["base_result"])
            self.assertEqual(start["base_result"], end["before"])


def verify_build(mac, traced):
    from importlib.util import module_from_spec, spec_from_file_location
    spec = spec_from_file_location("feature_generator", HERE/"generate.py")
    gen = module_from_spec(spec)
    spec.loader.exec_module(gen)
    images = load("small")["images"]
    need(digest((mac/"obj/gcc/cc1plus").read_bytes()) == images["base"], "reference image")
    need(digest((traced/"cc1plus").read_bytes()) == images["trace"], "traced image")
    with TemporaryDirectory(dir=traced) as tmp:
        out = Path(tmp)/"generated"
        gen.generate(mac/"src", out)
        for name in ("macro", "directives", "files", "lex", "incpath"):
            source = name+".cc"
            need((out/source).read_bytes() == (traced/source).read_bytes(), "source changed: "+name)
    print("Verified both compiler images and five generated source files")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--build", nargs=2, type=Path, metavar=("MAC", "TRACE"))
    args = p.parse_args()
    if args.build:
        verify_build(*args.build)
    unittest.main(argv=[__file__])
