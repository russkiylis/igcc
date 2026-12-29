#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import redirect_stdout
import io
import json
import unittest

import verify_heap as v


class Evidence(unittest.TestCase):
    def setUp(self):
        self.pins=json.loads((v.RESULTS/"checksums.json").read_text())

    def test_invalid_clock(self):
        for key in ("cpu","wall","rss"):
            report=v.read("first",self.pins)
            report["cases"]["settings"]["rounds"][0]["base"][key]=0
            with self.assertRaises(ValueError):
                v.single(report,v.INITIAL,tuple(v.POLICIES),2)

    def test_order_instrumentation_and_evidence(self):
        with redirect_stdout(io.StringIO()):
            for what in ("order","rss","output","probe","time","overlap","source"):
                report=v.read("parallel",self.pins)
                run=report["runs"][0]
                row=run["grow140"]["results"]["qt"]
                if what=="order":
                    run["order"].reverse()
                elif what=="rss":
                    row["rss"]=None
                elif what=="output":
                    row["product"]["obj"]="b"*64
                elif what=="probe":
                    row["gc_ns"]=0
                elif what=="time":
                    report["probe"]["base"]["action"]["gc_ns"]=0
                elif what=="overlap":
                    run["grow140"]["elapsed"]=1
                elif what=="source":
                    report["names"].pop()
                with self.assertRaises(ValueError,msg=what):
                    v.family(report,2,4)

    def test_controls(self):
        for n in (2,4):
            orders=[v.order(v.f.TOOLS,i) for i in range(n)]
            self.assertEqual(sum(order[0]=="base" for order in orders), n//2)
        with self.assertRaises(ValueError):
            v.read("serial",dict(self.pins,serial="0"*64))


if __name__=="__main__":
    unittest.main()
