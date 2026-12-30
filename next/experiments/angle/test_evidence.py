#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Negative checks on the timings and outputs in the small linked experiment."""
from copy import deepcopy
import gzip
import json
from unittest import TestCase,main

import verify_angle as v
import verify_scale as parallel
import verify_trim as compact


class Evidence(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first=json.load(gzip.open(v.RESULTS/"first.json.gz"))

    def setUp(self):
        self.d=deepcopy(self.first)
        self.r=self.d["runs"][1]

    def reject(self):
        with self.assertRaises(ValueError):
            v.validate(self.d,"first")

    def test_anchor(self):
        v.validate(self.d,"first")

    def test_command(self):
        self.d["options"]="other flags"
        self.reject()

    def test_engine(self):
        self.d["compiler"]["angle"]=self.d["compiler"]["lab5"]
        self.reject()

    def test_changed_header(self):
        self.d["runtime"]["plan.py"]=self.d["runtime"]["editor.py"]
        self.reject()

    def test_missing_object(self):
        del self.d["products"][1]["objects"]["mocs_compilation.cpp"]
        self.reject()

    def test_stale_executable(self):
        self.d["products"][2]["app"]=self.d["products"][1]["app"]
        self.reject()

    def test_old_step(self):
        self.r["steps"][1]["products"]=self.r["steps"][0]["products"]
        self.reject()

    def test_relinked_before_object(self):
        self.r["steps"][2]["edges"][v.APP]=[0,1]
        self.reject()

    def test_missing_verification(self):
        check=json.load(gzip.open(v.RESULTS/"check.json.gz"))
        check["runs"][0]["report"]["steps"][0]["verified"]=0
        with self.assertRaises(ValueError):
            v.validate(check,"check")

    def test_wrong_slot(self):
        self.r["report"]["steps"][1]["events"][0]["slot"]=2
        self.reject()

    def test_parallelism(self):
        data=json.load(gzip.open(parallel.BASE/"j12-balanced.json.gz"))
        step=data["runs"][0]["steps"][0]
        order=[*sorted(data["products"][0]["objects"]),v.LIB,v.APP]
        step["edges"]={k:[i,i+1] for i,k in enumerate(order)}
        with self.assertRaisesRegex(ValueError,"not saturated"):
            parallel.check("j12-balanced",data,self.first)

    def test_trim(self):
        data=json.load(gzip.open(compact.BASE/"j12-first.json.gz"))
        data["runs"][1]["report"]["steps"][0]["trimmed"]=0
        with self.assertRaises(ValueError):
            compact.check(data,12)


if __name__=="__main__":
    main()
