#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from unittest import TestCase,main
import time_profile as p

LOG="""BOLT-INFO: 7593 out of 52410 functions in the binary (14.5%) have non-empty execution profile
BOLT-INFO: 586 functions with profile could not be optimized
"""
EXTRA="""BOLT-WARNING: 13 (0.2% of all profiled) functions have invalid (possibly stale) profile.
BOLT-WARNING: 5566028 out of 2479964399 samples in the binary (0.2%) belong to functions with invalid profile.
"""


class Profile(TestCase):
    def test_layout(self):
        self.assertEqual(p.layout(LOG+EXTRA),dict(profiled=7593,skipped=586,stale=13,stale_samples=5566028))
        self.assertEqual(p.layout(LOG),dict(profiled=7593,skipped=586,stale=0,stale_samples=0))
        for text in ("",EXTRA,LOG+LOG,LOG+EXTRA+EXTRA):
            with self.assertRaises(ValueError):
                p.layout(text)

    def test_order(self):
        self.assertTrue(all(set(col)==set(p.SIDES) for col in zip(*(p.order(i) for i in range(4)))))
        self.assertEqual(len({(a,b) for i in range(4) for a,b in zip(p.order(i),p.order(i)[1:])}),12)


if __name__=="__main__":
    main()
