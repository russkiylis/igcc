#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
import unittest

import verify_stream as v


class Stream(unittest.TestCase):
    def test_wrong_bytes_and_builds(self):
        doc=v.read("pilot",v.RESULTS)
        v.unit(doc,*v.UNITS["pilot"])
        for tag in ("wrong","missing","order","stream","clock","timing","source","asm"):
            broken=deepcopy(doc)
            k=broken["cases"]["main-debug"]
            row=k["rows"][1]
            trial=row["stream"]
            if tag=="wrong":
                trial["product"]["obj"]="0"*64
            elif tag=="missing":
                k["controls"].pop()
            elif tag=="order":
                row["order"].reverse()
            elif tag=="stream":
                trial["early_bytes"]=trial["bytes"]+1
            elif tag=="clock":
                trial["first_ns"]=trial["frontend_ns"]+1
            elif tag=="timing":
                trial["compare_ns"]+=1
            elif tag=="source":
                k["sources"].reverse()
            else:
                row["serial"]["early_bytes"]=trial["early_bytes"]
            with self.subTest(tag=tag),self.assertRaises(ValueError):
                v.unit(broken,*v.UNITS["pilot"])

    def test_wrong_cmake_steps(self):
        doc=v.read("app-pilot",v.RESULTS)
        v.build(doc,*v.BUILDS["app-pilot"])
        for tag in ("version","driver","late","group","no stream","no link","serial","order","object"):
            broken=deepcopy(doc)
            row=broken["runs"][1]
            events=row["report"]["steps"]
            event=events[1]["events"][0]
            if tag=="version":
                row["report"]["version"]=v.a.pipe.ORIGINAL
            elif tag=="driver":
                broken["images"]["stream"]["runtime"]["pipeline.py"]="0"*64
            elif tag=="late":
                event["early_bytes"]=0
            elif tag=="group":
                events[2]["events"][0]["early_bytes"]=1
            elif tag=="no stream":
                del event["early_bytes"]
            elif tag=="no link":
                row["steps"][1]["ninja"]["edges"]["link"]=0
            elif tag=="serial":
                broken["runs"][0]["report"]["steps"][1]["events"][0]["early_bytes"]=1
            elif tag=="order":
                broken["runs"].reverse()
            else:
                row["steps"][1]["products"]=row["steps"][0]["products"]
            with self.subTest(tag=tag),self.assertRaises(ValueError):
                v.build(broken,*v.BUILDS["app-pilot"])


if __name__=="__main__":
    unittest.main()
