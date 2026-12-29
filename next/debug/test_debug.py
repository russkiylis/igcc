#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reject stale outputs, missing checks, impossible stream totals and partial rebuilds."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from unittest import TestCase, main

import verify_debug as v


class Evidence(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.info=json.loads((v.RESULTS/"identity.json").read_text())
        cls.engine,cls.client=cls.info["cc1plus"],cls.info["client"]

    def reject(self,fn,*args):
        with redirect_stdout(StringIO()),self.assertRaises(ValueError):
            fn(*args)

    def test_stream(self):
        doc=v.read("sdktool-debug-pilot",v.RESULTS)
        event=doc["runs"][0]["report"]["steps"][2]["events"][0]
        v.state.transport(event)
        self.assertEqual(event["mode"],"nested")
        for change in (dict(body=False),dict(early_bytes=event["bytes"]+1),
                       dict(compare_ns=0),dict(mode="qml"),dict(bytes=193*1024*1024),
                       dict(overlap=False),dict(polls=0),dict(assemble_ns=event["assemble_ns"]+1)):
            self.reject(v.state.transport,{**event,**change})

    def test_siblings(self):
        doc=v.read("switches",v.RESULTS)
        d=doc["sessions"][3]
        f=d["steps"][1]["files"]["a"]
        f["line"]="999"
        self.reject(v.state.nested,doc,self.engine,self.client)
        f["line"]="3"
        d["report"]["steps"][1]["events"][0].pop("overlap")
        self.reject(v.state.nested,doc,self.engine,self.client)

    def test_smoke(self):
        doc=v.read("smoke",v.RESULTS)
        r=doc["sessions"][0]["steps"][4]["step"]
        r["events"][0]["result"]="shared"
        self.reject(v.state.basic,doc,self.engine,self.client)

    def test_untimed_control(self):
        doc=v.read("controls-debug-checked",v.RESULTS)
        args=(self.engine,"controls","debug","checked")
        step=doc["runs"][0]["report"]["steps"][0]
        step["verified"]-=1
        self.reject(v.apps.check,doc,*args)
        step["verified"]+=1
        next(e for e in step["events"] if e["result"]=="shared")["object"]="0"*64
        self.reject(v.apps.check,doc,*args)

    def test_unsupported_flags(self):
        doc=v.read("fallbacks",v.RESULTS)
        current=doc["runs"]["current"]
        current["live"][0]["split"]["extra"].clear()
        self.reject(v.fallbacks.check,doc)
        doc=v.read("fallbacks",v.RESULTS)
        doc["runs"]["system"]["report"]["steps"][1]["served"]=1
        self.reject(v.fallbacks.check,doc)

    def test_injected_mismatch(self):
        doc=v.read("faults",v.RESULTS)
        for key in ("obj","deps"):
            case=deepcopy(doc)
            case["cases"][key]["exit"]=0
            self.reject(v.faults.validate,case,self.engine,self.client)
            case=deepcopy(doc)
            case["cases"][key]["programs"][-1]["binary"]="1"*64
            self.reject(v.faults.validate,case,self.engine,self.client)

    def test_replay_order_and_inputs(self):
        doc=v.read("sdktool-debug-balanced",v.RESULTS)
        args=(self.engine,"sdktool","debug","balanced")
        doc["runs"].reverse()
        self.reject(v.apps.check,doc,*args)
        doc["runs"].reverse()
        doc["runs"][0]["steps"][1]["ninja"]["edges"]["link"]=0
        self.reject(v.apps.check,doc,*args)
        doc["runs"][0]["steps"][1]["ninja"]["edges"]["link"]=1
        doc["runs"][1]["steps"][4]["products"]="0"*64
        self.reject(v.apps.check,doc,*args)

    def test_dialects(self):
        doc=v.read("edit-dialects",v.RESULTS)
        event=doc["sessions"][0]["report"]["steps"][0]["events"][0]
        self.assertEqual(event["mode"],"literal")
        event["mode"]="single"
        self.reject(v.extra.debug_cases.validate,doc,"dialects")

    def test_rebuilt(self):
        doc=v.read("rebuild",v.RESULTS)
        doc["units"]["parser.cc"]=v.apps.LAB["units"]["parser.cc"]
        self.reject(v.rebuild,doc,self.info)
        doc["units"]["parser.cc"]=self.info["units"]["parser.cc"]
        doc["changed"].append(v.deb_files.LIB+"pipeline.py")
        self.reject(v.rebuild,doc,self.info)


if __name__=="__main__":
    main()
