#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import contextlib
import copy
import io
import json
import unittest

import verify_manager as v


class TestManager(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ids=json.loads((v.RESULTS/"identity.json").read_text())
        cls.data=v.read("basic",cls.ids)
        cls.edges=v.read("edges",cls.ids)

    def test_order_has_no_favorite(self):
        labels=set(v.SIDES)
        for column in zip(*v.ORDERS,strict=True):
            self.assertEqual(set(column),labels)
        pairs=[p for row in v.ORDERS for p in zip(row,row[1:])]
        self.assertEqual(len(pairs),12)
        self.assertEqual(set(pairs),{(x,y) for x in labels for y in labels if x!=y})

    def test_timing_failures(self):
        for problem in ("count","order","product","duration"):
            doc=copy.deepcopy(self.data)
            row=doc["cases"]["main"]
            if problem=="count":
                row["counters"]["empty"]=row["counters"]["work"]+1
            elif problem=="order":
                row["times"][1]["order"].reverse()
            elif problem=="product":
                row["products"]["both"]["obj"]="9"*64
            else:
                row["times"][0]["normal"]=0
            with self.subTest(problem=problem),self.assertRaises(ValueError),contextlib.redirect_stdout(io.StringIO()):
                v.measurements(doc,self.ids["passes"],v.COST,8,v.OLD_INPUTS)

    def test_flags(self):
        for problem in ("diagnostic","dump","checking"):
            doc=copy.deepcopy(self.edges)
            tests=doc["tests"]
            if problem=="diagnostic":
                for s in tests["dead"]["outputs"].values():
                    s["stderr"]=v.EMPTY
            elif problem=="dump":
                tests["dumps"]["reports"]["masks"].pop("tree.log")
            else:
                tests["verify"]["counters"]["empty"]=1
            with self.subTest(problem=problem),self.assertRaises(ValueError):
                v.edge_tests(doc)

    def test_source(self):
        with self.assertRaises(ValueError):
            v.manager.generate(b"wrong GCC source")


if __name__=="__main__":
    unittest.main()
