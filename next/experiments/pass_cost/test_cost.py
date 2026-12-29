#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import copy
import json
import unittest

import verify_cost as v


class ObservationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        keys=json.loads((v.RESULTS/"digests.json").read_text())
        cls.doc=v.read("ordinary",keys)
        cls.debug=v.read("debug",keys)
        cls.samples=v.read("samples",keys)

    def test_changed_output_or_stage(self):
        for key in ("time","object","index","pass_count","order","child","missing_setup"):
            item=copy.deepcopy(self.doc["cases"]["main"])
            row=item["runs"][1]
            if key=="time":
                row["stages"]["function"]["ns"] += 1
            elif key=="object":
                row["product"]["obj"]="1"*64
            elif key=="index":
                row["passes"][0]["index"] += 1
            elif key=="pass_count":
                row["passes"][1]["count"] += 1
            elif key=="order":
                item["runs"].reverse()
            elif key=="child":
                row["child"]=0
            else:
                del row["setup_ns"]
            with self.subTest(key=key),self.assertRaises((ValueError,KeyError)):
                v.case("main",item,3)

    def test_debug_control(self):
        item=copy.deepcopy(self.debug["cases"]["tasks"])
        item["producer_control"].append(".text")
        with self.assertRaises(ValueError):
            v.case("tasks",item,2)

    def test_lost_signal(self):
        doc=copy.deepcopy(self.samples)
        doc["cases"]["main"]["series"][0]["total"]-=1
        with self.assertRaises(ValueError):
            v.sampled(doc,self.doc,12)

    def test_symbol_ranges(self):
        table=v.s.Map("10 4 t small\n10 8 T large\n18 4 b data\n20 2 W weak\n23 0 T empty\n")
        self.assertEqual(table.symbol(0),"<outside compiler text>")
        self.assertEqual(table.symbol(0x17),"large")
        self.assertEqual(table.symbol(0x18),"<unassigned>")
        self.assertEqual(table.symbol(0x20),"weak")
        self.assertEqual(table.symbol(0x23),"<unassigned>")


if __name__=="__main__":
    unittest.main()
