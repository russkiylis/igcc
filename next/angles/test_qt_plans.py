#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the interval model independently and reject inconsistent planner evidence."""
from copy import deepcopy
from itertools import combinations_with_replacement
from unittest import TestCase,main

import qt_plans as p


class Intervals(TestCase):
    def test_independent_groups(self):
        rows=[{"output":str(i)} for i in range(6)]
        clock=dict(zip(map(str,range(6)),((0,2),(2,3),(5,9),(6,8),(7,9),(7,10)),strict=True))
        self.assertEqual(p.occupancy([[0,1],[2,3],[4,5]],rows,clock),
                         dict(starts=5,reuses=1,pairs=3,overlap=2))

    def test_peak_simultaneous(self):
        windows=[(a,b) for a in range(4) for b in range(a+1,5)]
        for group in combinations_with_replacement(windows,5):
            peak=max(sum(a<=time<b for a,b in group) for time in range(4))
            self.assertEqual(p.starts(reversed(group)),peak)

    def test_interval(self):
        for start,end in ((-1,2),(2,1),(3,3),(True,2),(1,2.0)):
            with self.assertRaises(ValueError):
                p.starts([(start,end)])


class Plans(TestCase):
    @classmethod
    def setUpClass(cls):
        data=p.report()
        cls.base=data["plans"]["both-2"]
        cls.rows,cls.times,_=p.c.inputs()

    def flaw(self,mutation):
        d=deepcopy(self.base)
        mutation(d)
        with self.assertRaises(ValueError):
            p.summarize("both-2",d,self.rows,self.times)

    def test_unverified_claims(self):
        for k,v in (("simulate",False),("minimum",3),("shared",8691),("angles",False),
                    ("blocked",["cache"]),("guards",False)):
            self.flaw(lambda d:d["command"].update({k:v}))

    def test_corrupted_groups(self):
        self.flaw(lambda d:d["groups"].pop())
        self.flaw(lambda d:d["groups"][0].append(d["groups"][1][0]))
        self.flaw(lambda d:d.update(labels=d["labels"][:-1]))

    def test_coverage_and_overlap(self):
        out=p.summarize("both-2",self.base,self.rows,self.times)
        self.assertEqual(out["members"]+out["other"]+out["individual"],8691)
        self.assertEqual(out["intervals"],dict(starts=1342,reuses=810,pairs=218,overlap=180))


if __name__=="__main__":
    main()
