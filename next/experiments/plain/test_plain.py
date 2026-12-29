#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the timing design and the data underlying the standalone driver comparison."""
from copy import deepcopy
import json
from unittest import TestCase, main

from verify_plain import RESULTS, SIDES, clocks, products, read, stats


class TestPlain(TestCase):
    @classmethod
    def setUpClass(cls):
        identity=json.loads((RESULTS/"identity.json").read_text())
        cls.sample=read(RESULTS,"screen",identity)["cases"]["main"]

    def test_products(self):
        for side in SIDES:
            for k in ("stderr","obj","deps","status"):
                data=deepcopy(self.sample["products"])
                products(data)
                data[side][k]=1 if k=="status" else "0"*64
                with self.assertRaises(ValueError):
                    products(data)

    def test_clocks(self):
        rows=deepcopy(self.sample["times"])
        clocks(rows,4)
        for k in SIDES:
            self.assertEqual(stats(rows,k,k),(0,0))
        with self.assertRaises(ValueError):
            clocks(rows[:-1],4)
        rows[1]["order"].reverse()
        with self.assertRaises(ValueError):
            clocks(rows,4)
        rows[1]["order"].reverse()
        rows[1]["previous"]["cpu"]=False
        with self.assertRaises(ValueError):
            clocks(rows,4)

    def test_ratios(self):
        rows=[{"x":{"wall":a},"y":{"wall":b}} for a,b in ((10,6),(50,20),(1,9),(5,3))]
        ratio,wins=stats(rows,"x","y")
        self.assertEqual(wins,3)
        self.assertAlmostEqual(ratio,-0.4)


if __name__=="__main__":
    main()
