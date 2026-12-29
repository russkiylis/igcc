#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from fractions import Fraction
import unittest
from consistency import pair


class Pairing(unittest.TestCase):
    def setUp(self):
        self.rows=[dict(side=k,steps=[{"wall":n} for n in t]) for k,t in
                   (("base",(3,1,9)),("lab",(2,2,3)),("lab",(8,1,4)),("base",(8,1,8)))]

    def check(self):
        return pair(self.rows,"lab",2,2,("base",))["base"]

    def test_ratios(self):
        clean,series,edits=self.check()
        self.assertEqual(clean,[Fraction(3,2),1])
        self.assertEqual(series,[2,Fraction(9,5)])
        self.assertEqual(edits,[Fraction(1,2),3,1,2])
        self.assertEqual(sum(ratio>1 for ratio in edits),2)

    def test_incomplete(self):
        self.rows[0]["steps"].pop()
        with self.assertRaises(ValueError):
            self.check()

    def test_order(self):
        self.rows[2:]=self.rows[:2]
        with self.assertRaises(ValueError):
            self.check()

    def test_bad_clock(self):
        for v in (True,0,-1,1.0):
            self.rows[0]["steps"][0]["wall"]=v
            with self.assertRaises(ValueError):
                self.check()


if __name__=="__main__":
    unittest.main()
