#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from fractions import Fraction

import paired as p


def rows(base,trial):
    runs=[]
    for i in range(4):
        order=["abcd"[(i+j)%4] for j in (0,1,3,2)]
        line={k:dict(cpu=base,wall=trial if k=="b" else base) for k in order}
        runs.append(dict(line,order=order))
    return runs


class Effects(unittest.TestCase):
    def test_one_slow_file(self):
        r=p.compare({"small":rows(2,1),"other":rows(2,1),"big":rows(10,13)},"a","b")
        self.assertEqual((r["wins"],r["pairs"],r["files"]),(8,12,2))
        self.assertEqual(r["paired"],Fraction(1,2))
        self.assertEqual(r["combined"],Fraction(15,14))
        self.assertEqual((r["low"],r["high"]),(Fraction(1,2),Fraction(14,12)))
        self.assertEqual(r["cpu"],1)

    def test_order(self):
        r=rows(10,10)
        p.checks(r,4)
        for i,row in enumerate(r):
            row["order"]=["abcd"[(i+j)%4] for j in range(4)]
        with self.assertRaises(ValueError):
            p.checks(r,4)

    def test_invalid(self):
        r=rows(5,4)
        with self.assertRaises(ValueError):
            p.checks(r,8)
        r[2]["c"]["cpu"]=0
        with self.assertRaises(ValueError):
            p.checks(r,4)


if __name__=="__main__":
    unittest.main()
