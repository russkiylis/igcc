#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Mutation checks for packaged comparisons. No installed packages required."""
from copy import deepcopy
from unittest import TestCase, main

import verify_compare as v


class Comparison(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref=v.reference(True)
        cls.runtime=v.engines(v.reference(False))
        cls.screen=v.evidence("intel","screen")

    def setUp(self):
        self.data=deepcopy(self.screen)
        self.live=self.data["runs"][1]

    def validate(self):
        v.validate(self.data,"intel","screen",self.ref,self.runtime)

    def test_input(self):
        self.validate()

    def test_newer_cpu(self):
        self.data["host"]["features"].append("avx")
        with self.assertRaisesRegex(ValueError,"wrong host"):
            self.validate()

    def test_renamed_profile(self):
        self.data["compiler"]["lab6"]=self.data["compiler"]["lab5"]
        with self.assertRaisesRegex(ValueError,"compiler identity"):
            self.validate()

    def test_omitted_engine_module(self):
        self.data["runtime"]["lab6"].pop("extra.py")
        with self.assertRaisesRegex(ValueError,"compiler identity"):
            self.validate()

    def test_flags(self):
        self.live["report"]["angles"]=False
        with self.assertRaisesRegex(ValueError,"launch settings"):
            self.validate()

    def test_serial(self):
        order=[*self.data["products"][0]["objects"],v.v.LIB,v.v.APP]
        self.live["steps"][0]["edges"]={k:[i,i+1] for i,k in enumerate(order)}
        with self.assertRaisesRegex(ValueError,"actual concurrency"):
            self.validate()

    def test_idle(self):
        self.live["steps"][0]["idle"]={"count":0,"pss_kib":0}
        with self.assertRaisesRegex(ValueError,"parser lifetime"):
            self.validate()

    def test_moved_output(self):
        self.live["steps"][3]["products"]=self.live["steps"][2]["products"]
        with self.assertRaisesRegex(ValueError,"digest"):
            self.validate()


if __name__=="__main__":
    main()
