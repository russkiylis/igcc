#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The compatibility and reproduction checks should reject partial or mismatched records."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import gzip
import json
from unittest import TestCase, main

import verify_rebuild as r
import verify_standards as v


class Standards(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=json.load(gzip.open(v.BASE/"standards.json.gz"))

    def flaw(self,change):
        copy=deepcopy(self.report)
        change(copy)
        with self.assertRaises(ValueError),redirect_stdout(StringIO()):
            v.check(copy)

    @staticmethod
    def step(d):
        return d["runs"]["lab6"]["report"]["steps"][0]

    def test_standard_flag(self):
        self.flaw(lambda d:d["products"]["cases"].pop("long-option"))

    def test_unchecked(self):
        self.flaw(lambda d:self.step(d).update(verified=92))
        self.flaw(lambda d:self.step(d)["events"].pop())

    def test_long_flag(self):
        self.flaw(lambda d:self.step(d).update(direct=0))

    def test_control(self):
        self.flaw(lambda d:d["runs"]["gnu"].update(digest="0"*64))

    def test_mismatch_after_transfer(self):
        self.flaw(lambda d:self.step(d)["events"][1].update(object="8"*64))

    def test_omitted_source(self):
        self.flaw(lambda d:d["fixture"].pop("case0/paths.h"))


class Rebuild(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=json.loads(r.RESULT.read_bytes())

    def test_bindings(self):
        for key in ("source","asset","rebuild","before","after","manifest"):
            with self.subTest(key=key),self.assertRaises(ValueError):
                r.verify(dict(self.report,**{key:"0"*64}))

    def test_missing_objects(self):
        base=self.report["base"]
        for k in base:
            with self.subTest(field=k),self.assertRaises(ValueError):
                r.verify(dict(self.report,base=dict(base,**{k:0})))

    def test_missing_unit(self):
        result=deepcopy(self.report)
        result["units"].pop("libcpp/lex.cc")
        with self.assertRaises(ValueError):
            r.verify(result)

    def test_different_recipe(self):
        result=deepcopy(self.report)
        result["scripts"].pop("isolate")
        with self.assertRaises(ValueError):
            r.verify(result)


if __name__=="__main__":
    main()
