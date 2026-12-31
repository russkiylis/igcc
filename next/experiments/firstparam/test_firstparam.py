#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check source isolation, synthetic workloads and report consistency."""
from copy import deepcopy
from hashlib import sha256
from unittest.mock import patch
import unittest

import generate as gen
from run import CASES, SUITE, source
from paired import schedule
from verify_results import compare


def fixture():
    name = "global-256"
    inputs = {name: sha256(source(name).encode()).hexdigest()}
    block, _, order = next(schedule(inputs, 2, 7))
    row = dict(id=block, case=name, order=list(order),
               times=[[10, 20] if k else [20, 40] for k in order])
    return dict(suite=SUITE.name, seed=7, host=["Linux", "x86_64"], image="a"*64,
                negative=False, rounds=2, inputs=inputs, products={name: ["b"*64]*3}, blocks=[row])


class FirstParam(unittest.TestCase):
    def test_generator(self):
        raw = ("prefix\n" + gen.SIG + "{\n  return marker;\n}\n").encode()
        with self.assertRaises(ValueError):
            gen.render(raw, "decl.cc")
        with patch.object(gen, "PIN", sha256(raw).hexdigest()):
            self.assertEqual(gen.render(raw, "decl.cc", True), '#line 1 "decl.cc"\n' + raw.decode())
            text = gen.render(raw, "decl.cc")
            self.assertEqual(text.count(SUITE.selector), 1)
            self.assertEqual(text.count(SUITE.marker.decode()), 1)
            self.assertIn("#line 2\n" + gen.BODY, text)
            self.assertEqual(text.count("return marker;"), 1)
            prefix = gen.render(raw, "decl.cc", prefix=True)
            self.assertEqual(prefix.count(gen.PREFIX), 1)
            self.assertEqual(prefix.replace(gen.PREFIX, ""), text)
            with self.assertRaises(ValueError):
                gen.render(raw, "decl.cc", True, True)

    def test_source(self):
        for key in CASES:
            kind, count = key.split("-")
            text = source(key)
            if kind == "small":
                declarations = [s for s in text.splitlines() if s.startswith("int key")]
                self.assertEqual(len(declarations), 16_384)
                self.assertEqual(len(set(declarations)), len(declarations))
                self.assertEqual(text.count("int key0("), int(count))
                continue
            self.assertEqual(text.count("operator<<(" if kind == "stream" else "int lookup("), int(count))
            self.assertEqual(text.count("friend "), int(count) if kind in ("friend", "stream") else 0)
        with self.assertRaises(ValueError):
            source("friend--1")

    def test_control(self):
        data = fixture()
        control = deepcopy(data)
        control["negative"] = True
        stats = compare(data, control)
        self.assertEqual(stats["ab"]["global-256"]["wall"]["median_ratio"], .5)
        control["products"]["global-256"][2] = "d"*64
        compare(data, control)
        control["products"]["global-256"][1] = "e"*64
        with self.assertRaises(ValueError):
            compare(data, control)
        control = deepcopy(data)
        control["negative"] = True
        control["image"] = "0"*64
        with self.assertRaises(ValueError):
            compare(data, control)
        data["blocks"][0]["order"][0] ^= 1
        with self.assertRaises(ValueError):
            compare(data)


if __name__ == "__main__":
    unittest.main()
