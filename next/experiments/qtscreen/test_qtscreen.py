#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
from pathlib import Path
from random import Random
import unittest

from census import inventory
from select_cases import freeze, choose, combine
from run import CASES, HEAVY, LEGACY, MANIFEST, verify

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE/"results"/("mac-"+name+".json")).read_bytes())


class Screening(unittest.TestCase):
    def test_frozen(self):
        data = read("census")
        self.assertEqual(freeze(data),MANIFEST)
        self.assertEqual(len(data["cases"]),45)
        self.assertEqual(set(data["omitted"]),{"container/sharedmemory_unix.cpp"})
        self.assertEqual(len(CASES),9)
        self.assertEqual(len(set(CASES.values())),9)
        self.assertFalse(set(HEAVY) & set(LEGACY))
        self.assertEqual(CASES["node"],"interfaces/nodeinstanceserverinterface.cpp")
        order = sorted([*data["cases"],*data["omitted"]])
        Random(data["seed"]).shuffle(order)
        self.assertEqual([p for p in order if p not in data["omitted"]],list(data["cases"]))

    def test_reversed(self):
        data = read("census")
        rows = data["cases"]
        before = {key:{k:v for k,v in row.items() if k!="reverse_timing"} for key,row in rows.items()}
        first = {**data,"cases":before}
        other = {k:{**before[k],"timing":rows[k]["reverse_timing"]} for k in reversed(rows)}
        reverse = {**data,"cases":other,"reverse":True}
        self.assertEqual(combine(first,reverse),data)
        self.assertEqual(len(set(choose(other)) & set(MANIFEST["heavy"])),5)
        other[next(iter(other))]["products"] = []
        with self.assertRaisesRegex(ValueError,"products"):
            combine(first,reverse)

    @unittest.skipUnless(os.environ.get("QMLCOMM"), "requires original Qt Creator inputs")
    def test_sources(self):
        data = read("census")
        root = Path(os.environ["QMLCOMM"])
        self.assertEqual(set(inventory(root)),set(data["cases"])|set(data["omitted"]))
        from hashlib import sha256
        for path,row in data["cases"].items():
            self.assertEqual(sha256((root/path).read_bytes()).hexdigest(),row["input"])

    def test_comparison(self):
        data = read("smoke")
        stats = verify(data)
        self.assertEqual(stats["heavy"]["wall"]["pairs"],12)
        self.assertEqual(stats["heavy_without_node"]["wall"]["pairs"],10)
        self.assertIn("node",stats)
        with self.assertRaisesRegex(ValueError,"comparison"):
            verify({**data,"switch":None})
        with self.assertRaisesRegex(ValueError,"input"):
            verify({**data,"inputs":{}})
        data["blocks"][0]["order"] = [0,1,0,1]
        with self.assertRaisesRegex(ValueError,"order"):
            verify(data)


if __name__=="__main__":
    unittest.main()
