#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from unittest import TestCase, main

from verify_host import compare_training, verify_lineage, lineage
from time_host import digest


class Inputs(TestCase):
    def setUp(self):
        ids={k:digest(k.encode()) for k in ("g","w","go","wo","gn","wn","gp","wp","old")}
        a={"profiled":44,"skipped":5,"stale":0,"stale_samples":0}
        b=dict(a,stale=3,stale_samples=214)
        self.plain=dict(compiler=dict(previous=ids["go"],current=ids["gn"]),
                        inputs={"fresh/cpp.fdata":ids["gp"],"original/cc1plus":ids["g"]})
        self.isa=dict(compiler=dict(generic=ids["g"],wide=ids["w"],
                                    generic_bolt=ids["go"],wide_bolt=ids["wo"]),
                      inputs=dict(fdata=ids["old"]),layout=dict(generic_bolt=a,wide_bolt=b))
        self.data=deepcopy(dict(format=1,compiler=dict(generic_old=ids["go"],wide_old=ids["wo"],
                                                     generic_new=ids["gn"],wide_new=ids["wn"]),
                               inputs=dict(fdata=ids["old"],generic=ids["g"],wide=ids["w"],
                                           generic_new=ids["gp"],wide_new=ids["wp"]),
                               layout=dict(generic_old=a,wide_old=b,generic_new=a,wide_new=a)))

    def record(self):
        scripts=lineage.scripts()
        profiles={}
        for name in ("generic","wide"):
            for label in (name,name+"_repeat"):
                hashed=self.data["inputs"][name+"_new"]
                stage=[self.data["inputs"][name],self.data["inputs"]["fdata"],
                       scripts["../../tools/standard.cc"],lineage.JSONCPP,hashed]
                parts=[dict(rows=2,raw=digest(bytes([k])),sorted=digest(bytes([k]))) for k in range(4)]
                profiles[label]=dict(source=stage,workers=2 if label=="generic" else 1,
                                     tuned=[stage[0],hashed,self.data["compiler"][name+"_new"]],
                                     layout=self.data["layout"][name+"_new"],parts=parts,
                                     merged=dict(rows=5,raw=hashed,sorted=hashed))
        return dict(format=1,scripts=scripts,profiles=profiles)

    def test_trace(self):
        record=self.record()
        verify_lineage(record,self.data)
        for key in ("generic","wide","wide_repeat"):
            d=deepcopy(record)
            d["profiles"][key]["source"][0]=digest(b"unrelated input")
            with self.assertRaises(ValueError):
                verify_lineage(d,self.data)

    def test_missing_samples(self):
        d=self.record()
        d["profiles"]["generic_repeat"]["parts"].pop()
        with self.assertRaises(ValueError):
            verify_lineage(d,self.data)

    def test_foreign_profile(self):
        d=self.record()
        d["profiles"]["wide"]["tuned"][1]=self.data["inputs"]["generic_new"]
        with self.assertRaises(ValueError):
            verify_lineage(d,self.data)

    def test_fresh_identity_checked_independently(self):
        self.plain["compiler"]["current"]=digest(b"independent prior experiment")
        self.valid()
        d=self.record()
        d["profiles"]["generic"]["tuned"][2]=self.plain["compiler"]["current"]
        with self.assertRaises(ValueError):
            verify_lineage(d,self.data)

    def valid(self):
        compare_training(self.data,self.isa,self.plain)

    def test_correct(self):
        self.valid()

    def test_duplicate_profile(self):
        self.data["inputs"]["wide_new"]=self.data["inputs"]["generic_new"]
        with self.assertRaises(ValueError):
            self.valid()

    def test_different_image(self):
        self.data["compiler"]["wide_old"]=digest(b"other")
        with self.assertRaises(ValueError):
            self.valid()

    def test_lost_stale_samples(self):
        self.data["layout"]["wide_old"]["stale_samples"]=0
        with self.assertRaises(ValueError):
            self.valid()


if __name__=="__main__":
    main()
