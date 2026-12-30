# SPDX-License-Identifier: GPL-3.0-or-later
"""Protect the distinction between a faster archive step and a faster compiler."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from unittest import TestCase,main

import chart
import timing_summary as summary
from chart import v


class Linked(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref=v.c.reference(False)
        with redirect_stdout(StringIO()):
            cls.runtime=v.c.engines(cls.ref)
        cls.edits=v.changes(cls.ref,None)
        cls.pilot=chart.read("pilot")

    def check(self,row):
        v.validate(row,"pilot","intel",self.ref,self.runtime,self.edits)

    def setUp(self):
        self.row=deepcopy(self.pilot)
        self.native=self.row["runs"][1]

    def test_reference(self):
        self.check(self.row)
        base=v.HERE/"intel/results"
        self.assertEqual(v.digest(v.gzip.decompress((base/"pilot.json.gz").read_bytes())),
                         v.json.loads((base/"identity.json").read_bytes())["pilot"])

    def test_duration_series(self):
        self.assertEqual(summary.read()["balanced"]["lab6/native"][1], 7.409)
        source=v.json.loads(summary.SUMMARY.read_bytes())
        self.assertEqual(summary.extract(self.pilot,"intel","pilot"),
                         [[78288,12460,6801,5412], [78138,5887,263,2146]])
        self.native["steps"][1]["edges"].pop(v.qt.APP)
        with self.assertRaises(ValueError):
            summary.extract(self.row,"intel","pilot")
        rows=source["balanced"]
        for changed in (rows[:-1],rows+rows[:1],rows[::-1][0],rows[:1]+rows[2:]):
            with self.assertRaises(ValueError):
                summary.validate(changed,"balanced")
        for invalid in (True, None, 2.5, -1, 0, 3_600_000, "1"):
            bad=deepcopy(rows)
            bad[0][0]=invalid
            with self.assertRaises(ValueError):
                summary.validate(bad,"balanced")
        for index in (2,3):
            bad=deepcopy(rows)
            bad[0][index]=bad[0][1]
            with self.assertRaises(ValueError):
                summary.validate(bad,"balanced")

    def test_cpu_set_is_distinct_from_job_count(self):
        self.row["host"]["affinity"]=12
        with self.assertRaisesRegex(ValueError,"wrong host"):
            self.check(self.row)
        amd=v.json.load(v.gzip.open(v.HERE/"linked/results/pilot.json.gz"))
        v.validate(amd,"pilot","amd",self.ref,self.runtime,self.edits)
        for key in ("affinity","jobs"):
            value=deepcopy(amd)
            if key=="affinity":
                value["host"][key]=2
            else:
                value[key]=12
            with self.assertRaisesRegex(ValueError,"wrong host"):
                v.validate(value,"pilot","amd",self.ref,self.runtime,self.edits)
        times=chart.values(self.row)
        self.assertEqual(list(times),["lab6/gnu","lab6/native"])
        for ar,wall in times.values():
            self.assertLess(ar,wall)

    def test_changed_command(self):
        self.native["writer"]="gnu"
        with self.assertRaisesRegex(ValueError,"order"):
            self.check(self.row)

    def test_altered_archiver(self):
        self.row["binary"]="0"*64
        with self.assertRaisesRegex(ValueError,"archiver"):
            self.check(self.row)

    def test_member_order(self):
        self.row["members"].reverse()
        with self.assertRaisesRegex(ValueError,"members"):
            self.check(self.row)

    def test_regenerated_at_wrong_time(self):
        graph=self.native["steps"][1]["edges"]
        name,=graph.keys()-{v.qt.LIB,v.qt.APP}
        graph[v.qt.LIB][0]=graph[name][1]-1
        with self.assertRaisesRegex(ValueError,"before compilation"):
            self.check(self.row)

    def test_changed_probe(self):
        self.row["products"][3]["result"][0]+=1
        with self.assertRaises(ValueError):
            self.check(self.row)

    def test_duplicate_policy(self):
        self.row["runs"][0]=deepcopy(self.native)
        with self.assertRaisesRegex(ValueError,"order"):
            self.check(self.row)

    def test_repeated_change(self):
        key=self.row["changes"][2][0]
        self.row["products"][3]["objects"][key]=self.row["products"][1]["objects"][key]
        with self.assertRaises(ValueError):
            self.check(self.row)

    def test_missing_link(self):
        self.native["steps"][1]["edges"].pop(v.qt.APP)
        with self.assertRaises(ValueError):
            self.check(self.row)

    def test_wrong_clock(self):
        self.native["steps"][3]["ns"]=0
        with self.assertRaises(ValueError):
            self.check(self.row)


if __name__=="__main__":
    main()
