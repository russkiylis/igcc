#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay the fixed Qt 5 header-edit series and reject missing trials or cross-mode differences."""
import copy
import json
import lzma
from pathlib import Path
import unittest

import switch

HERE = Path(__file__).resolve().parent


def validate(d):
    require = switch.require
    require(d["experiment"] == switch.digest((HERE/"switch.py").read_bytes()) and
            d["script"] == switch.digest((HERE/"qt.py").read_bytes()), "different measurement program")
    require((d["machine"], d["cpus"], d["jobs"], d["rounds"], d["units"], d["selected"]) ==
            ("x86_64", 12, 6, 4, 17, 1) and len(d["trials"]) == 5, "incomplete comparison")
    compiler = d["compiler"]
    spec = (HERE.parent/"locations/full/build-info").read_text().splitlines()
    require(compiler["package"] == spec[0] == "igcc 0.4.1~exp3" and
            "cache key " + compiler["key"] in spec and
            all(compiler[k]+"  "+k in spec for k in ("cc1", "cc1plus")), "different frontends")
    require(compiler["patch"] == switch.digest((HERE/"cpp.patch").read_bytes()) and
            compiler["source"] == "19945ccf701d12ac8e7d0e54b78af8293a3436f9d467372019f89c6225e84c9a" and
            d["tools"]["ccache"] == "ccache version 4.11.2", "different cache variant")
    switch.check(d)
    expected = {"gcc": (0, 0), "depend": (0, 0), "cpp": (17, 17), "late": (0, 17), "seed": (16, 17)}
    for trial in d["trials"]:
        for name, series in trial.items():
            hits = tuple(series[k]["counters"]["preprocessed_cache_hit"] for k in ("conditional", "again"))
            require(hits == expected[name], (name, hits))


class Switching(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = HERE/"data/switch-amd64.json.xz"
        cls.data = json.loads(lzma.decompress(path.read_bytes()))

    def test_evidence(self):
        validate(self.data)

    def test_negative(self):
        for error in ("short", "deps", "miss", "binary", "schedule"):
            d = copy.deepcopy(self.data)
            step = d["trials"][2]["seed"]["conditional"]
            if error == "short":
                d["trials"].pop()
            elif error == "deps":
                step["dependencies"][next(iter(step["dependencies"]))] = "a"*64
            elif error == "miss":
                step["counters"]["preprocessed_cache_hit"] -= 1
                step["counters"]["cache_miss"] += 1
            elif error == "binary":
                d["compiler"]["cc1"] = "a"*64
            else:
                d["trials"][1], d["trials"][2] = d["trials"][2], d["trials"][1]
            with self.subTest(error=error), self.assertRaises(ValueError):
                validate(d)


if __name__ == "__main__":
    unittest.main()
