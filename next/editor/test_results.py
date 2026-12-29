#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Mutate the measured records. Do not accept stale output, wrong paths or missing checks."""
from copy import deepcopy
from contextlib import redirect_stdout
import io
import unittest

import verify_editor as v


class Reports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta=v.json.loads((v.RESULTS/"identity.json").read_text())

    def test_smoke(self):
        report=v.load("smoke",self.meta)
        for field in ("status","answer","hash","report"):
            d=deepcopy(report)
            rows=d["sessions"][3]["steps"]
            if field=="status":
                rows[7]["step"]["status"]=0
            elif field=="answer":
                rows[4]["answer"]-=28
            elif field=="hash":
                rows[7]["step"]["events"][0]["diagnostic_sha256"]="absent"
            else:
                rows[9]["step"]["reused_plan"]=True
            with self.subTest(field=field),self.assertRaises(ValueError):
                v.smoke(d,self.meta)

    def test_sdk(self):
        report=v.load("lean",self.meta)
        for field in ("order","counter","timer","mode","code","application","version","driver"):
            d=deepcopy(report)
            run=next(r for r in d["runs"] if r["side"]=="live")
            final=run["report"]["steps"][-1]
            if field=="order":
                d["runs"].reverse()
                d["runs"][0]["side"]="unknown"
            elif field=="counter":
                final["served"]=0
            elif field=="timer":
                run["steps"][-1]["ns"]=1
            elif field=="mode":
                final["events"][0]["mode"]="nested"
            elif field=="code":
                d["edits"][2]["source"]="0"*64
            elif field=="application":
                d["products"][-1]["binary"]=d["products"][-2]["binary"]
            elif field=="version":
                run["report"]["version"]=v.BASE["version"]
            else:
                d["runtime"]["editor.py"]="0"*64
            with self.subTest(field=field),self.assertRaises(ValueError):
                v.sdk(d,"lean",False)

    def test_rebuild(self):
        initial=v.load("rebuild",self.meta)
        with redirect_stdout(io.StringIO()):
            for key in ("deb","client","sources","profile","demo","changes","lang","dispute"):
                d=deepcopy(initial)
                if key=="deb":
                    d["original"]["deb"]="0"*64
                elif key=="client":
                    d["rebuilt"]["client"]="0"*64
                elif key=="sources":
                    del d["units"]["files.cc"]
                elif key=="profile":
                    d["profile"]=self.meta["fdata"]
                elif key=="demo":
                    d["demo"]["pairs"][0]["shared"]["rows"][0]["obj"]="0"*64
                elif key=="changes":
                    d["changed"].append("unexpected.py")
                elif key=="lang":
                    d["dialects"]["engine"]=v.compiler("0"*64)
                else:
                    d["dialects-edit"]["sessions"][0]["report"]["steps"][1]["verified"]=0
                with self.subTest(key=key),self.assertRaises(ValueError):
                    v.rebuild(d,self.meta)

    def test_additional_projects(self):
        for key in ("tasks","debug","controls"):
            with self.subTest(key=key), redirect_stdout(io.StringIO()):
                data={k:v.load(k,self.meta) for k in (key,key+"-check")}
                v.pair(data,key)
                check=data[key+"-check"]["runs"][0]["report"]["steps"][-1]
                check["verified"]=0
                with self.assertRaises(ValueError):
                    v.pair(data,key)


if __name__=="__main__":
    unittest.main()
