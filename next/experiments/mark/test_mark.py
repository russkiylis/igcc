#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import redirect_stdout
from copy import deepcopy
import gzip
import io
import json
import unittest

import verify_mark as v


class TestedMark(unittest.TestCase):
    def test_invalid_unit(self):
        with self.assertRaises(ValueError):
            v.mark.generate(b"gcc")

    def test_controls(self):
        report=json.loads(gzip.decompress((v.t.HERE/"results/first.json.gz").read_bytes()))
        with redirect_stdout(io.StringIO()):
            v.check(report)
            for key in ("order","object","check","counts","probe","input","mode"):
                r=deepcopy(report)
                item=r["cases"]["utils"]
                if key=="order":
                    item["runs"][0]["order"].reverse()
                elif key=="object":
                    item["runs"][2]["medium"]["product"]["obj"]="a"*64
                elif key=="check":
                    item["checks"]["small"]["product"]["status"]=1
                elif key=="counts":
                    item["checks"]["large"]["counts"][0]["hits"]=10**18
                elif key=="probe":
                    item["runs"][0]["off"]["gc_ns"]=1
                elif key=="input":
                    item["input"]="3"*64
                else:
                    item["checks"].pop("medium")
                with self.subTest(key=key),self.assertRaises(ValueError):
                    v.check(r)


if __name__=="__main__":
    unittest.main()
