#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
import unittest

import verify_depth as v


class Checkpoints(unittest.TestCase):
    def test_wrong_prefix_and_clock(self):
        doc,_=v.read("pilot")
        v.check(doc,1,3,{})
        for name in ("setup","body","later","order","stale","recovery","flags","source","cut","tokens"):
            r=deepcopy(doc)
            case=r["cases"]["tasks"]
            pair=case["rounds"][0]
            late=pair["definition"]
            if name=="setup":
                late["setup"]=late["live"]
            elif name=="body":
                late["rows"][0]["ns"]+=1
            elif name=="later":
                late["rows"][1]["product"]["deps"]="1"*64
            elif name=="order":
                pair["order"].reverse()
            elif name=="stale":
                case["recovery"]["refused"]["obj"]="f"*64
            elif name=="recovery":
                case["recovery"]["resumed"]=case["controls"][0]
            elif name=="flags":
                case["flags"]=r["cases"]["main"]["flags"]
            elif name=="source":
                case["inputs"][2]=case["inputs"][0]
            elif name=="cut":
                case["cuts"].reverse()
            else:
                late["tokens"]=pair["headers"]["tokens"]
            with self.subTest(name=name),self.assertRaises(ValueError):
                v.check(r,1,3,{})


if __name__=="__main__":
    unittest.main()
