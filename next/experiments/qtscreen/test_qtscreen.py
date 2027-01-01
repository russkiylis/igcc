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
    def test_linux_cpp_paths(self):
        reports = [
            ("shortwalk", "ab", 162240, "bf560c2cb989e3312b3358c2283dcff93e4300e91f068a13a4ea139d741fd82c"),
            ("pathmiss", "ab", 162271, "3321b00f433a77a0a47e154daae7398bca9be7521e75c24f59824c22880812de"),
            ("pathmiss", "aa", 162276, "3321b00f433a77a0a47e154daae7398bca9be7521e75c24f59824c22880812de"),
        ]
        for name, kind, seed, image in reports:
            with self.subTest(name=name, kind=kind):
                path = HERE.parent/name/("linux-"+kind+".json")
                data = json.loads(path.read_bytes())
                self.assertEqual(data["host"], ["Linux", "x86_64"])
                self.assertEqual(data["switch"], name)
                self.assertEqual(data["seed"], seed)
                self.assertEqual(data["rounds"], 4)
                self.assertEqual(data["images"], [image, image])
                self.assertIs(data["negative"], kind == "aa")
                stats = verify(data)["all"]
                for clock in ("wall", "cpu"):
                    self.assertEqual(stats[clock]["pairs"], 36)
                if kind == "aa":
                    trial = json.loads(path.with_name("linux-ab.json").read_bytes())
                    self.assertEqual(data["products"], trial["products"])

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
