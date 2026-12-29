#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from collections import Counter
from copy import deepcopy
import unittest

from verify_isa import *


class TestTuning(unittest.TestCase):
    def test_tune(self):
        recipe=(HERE/"../../tools/tune").read_bytes()
        self.assertEqual(digest(recipe),"608adb6c79b44c353b95f7a77dcd3a609df008a0d8a6888cd226b49762760fce")
        new=bench.widened(recipe)
        self.assertEqual(new.count(b"-march=x86-64-v3"),1)
        self.assertEqual(new.replace(b"-march=x86-64-v3",b"-march=x86-64"),recipe)
        for bad in (new,b"-march=native",recipe+new):
            with self.assertRaises(ValueError):
                bench.widened(bad)

    def test_order(self):
        pairs=Counter()
        for i in range(4):
            labels=bench.order(i)
            self.assertEqual(set(labels),set(SIDES))
            pairs.update(zip(labels,labels[1:]))
        self.assertEqual(len(pairs),12)
        self.assertEqual(set(pairs.values()),{1})

    def test_leak(self):
        ids={k:digest(k.encode()) for k in SIDES}
        ref={k:dict(flags=flags,status=0,macros={s:digest((k+s).encode()) for s in target.DIALECTS},
                    products={x:digest((k+x).encode()) for x in ("sample.o","sample.d","probe")})
             for k,flags in target.TARGETS.items()}
        d=dict(format=1,script=digest((HERE/"target.py").read_bytes()),program=digest(target.TEXT),
               helpers=bench.scripts(),results={k:deepcopy(ref) for k in SIDES},
               compiler={k:machine(x) for k,x in ids.items()})
        meta={"compiler":ids}
        check_target(d,meta)
        d["results"]["wide"]["default"]["macros"]=ref["v3"]["macros"]
        with self.assertRaises(ValueError):
            check_target(d,meta)
        d["results"]["wide"]=deepcopy(ref)
        d["results"]["generic_bolt"]["v3"]["products"]["probe"]="1"*64
        with self.assertRaises(ValueError):
            check_target(d,meta)

    def test_layout(self):
        sample=dict(profiled=42000,skipped=23,stale=0,stale_samples=0)
        for change in (dict(stale_samples=2),dict(skipped=-12),dict(profiled=0)):
            with self.assertRaises(ValueError):
                check_layout(dict(generic_bolt={**sample,**change},wide_bolt=sample))


if __name__=="__main__":
    unittest.main()
