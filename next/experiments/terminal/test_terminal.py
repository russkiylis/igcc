#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from unittest import TestCase,main
from verify_terminal import SIDES,digest,measure,verify_products,verify_times


class Terminal(TestCase):
    def test_trial(self):
        rows=[dict(order=measure.order(i),**{s:dict(wall=i+1,cpu=i+1) for s in SIDES}) for i in range(8)]
        verify_times(rows,8)
        for item in ("order","previous"):
            bad=[r.copy() for r in rows]
            bad[0][item]=rows[1]["order"] if item=="order" else {"wall":True,"cpu":0}
            with self.assertRaises(ValueError):
                verify_times(bad,8)

    def test_mismatch(self):
        ref=dict(obj=digest(b"a"),deps=digest(b"b"),status=0,stderr=digest(b""))
        p={k:ref for k in (*SIDES,"direct")}
        verify_products(p)
        for col in ref:
            with self.assertRaises(ValueError):
                verify_products(dict(p,gnu={**ref,col:None}))


if __name__=="__main__":
    main()
