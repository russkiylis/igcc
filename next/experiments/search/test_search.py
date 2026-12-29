#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
import unittest
import verify_search as v


def read(k):
    return v.json.load(v.gzip.open(v.RESULTS/(k+".json.gz")))


class SearchTest(unittest.TestCase):
    def test_generated_source_pin(self):
        for mode in v.history.MODES:
            with self.assertRaises(ValueError):
                v.history.generate(b"unmatched release",mode)

    def test_query_kind(self):
        doc=read("reasons")
        doc["cases"]["settings"]["observed"]["reason"][1]=2
        with self.assertRaises(ValueError):
            v.refusals(doc)

    def test_stale_output(self):
        for k in ("new-header","new-link","pch-directory","permission","lower"):
            doc=read("changes")
            item=doc["cases"][k]
            item["after"]=item["base"]
            with self.subTest(k=k),self.assertRaises(ValueError):
                v.guards(doc)

    def test_names(self):
        doc=read("after")
        item=doc["cases"]["retarget-include-only"]
        item["trial"]=item["initial"]
        with self.assertRaises(ValueError):
            v.spellings(doc,False)

    def test_session(self):
        original=read("messages")
        probe=read("reasons")
        for k in ("setup","order","product","total"):
            doc=deepcopy(original)
            s=doc["cases"]["messagemanager"]["sessions"][2]
            if k=="setup":
                s["prepared"][0]["setup_ns"]=0
            elif k=="order":
                s["order"].reverse()
            elif k=="product":
                s["prepared"][1]["product"]["obj"]="1"*64
            else:
                s["direct_ns"]-=1
            with self.subTest(k=k),self.assertRaises(ValueError):
                v.sessions(doc,probe,None,"messagemanager",6)


if __name__=="__main__":
    unittest.main()
