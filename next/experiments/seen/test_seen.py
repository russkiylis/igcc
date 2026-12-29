#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import redirect_stdout
import copy
import io
import os
import subprocess
from tempfile import TemporaryDirectory
import unittest
import verify_seen as v


def read(k):
    return v.json.load(v.gzip.open(v.RESULTS/(k+".json.gz")))


class LeafTest(unittest.TestCase):
    def test_set(self):
        with TemporaryDirectory() as tmp:
            exe=v.Path(tmp)/"exercise"
            subprocess.run(["c++","-std=c++17","-Wall","-Wextra","-O2",v.HERE/"exercise.cc","-o",exe],check=True)
            for label in ("normal","flat","count"):
                p=subprocess.run([exe],env=dict(os.environ,IGCC_EXPERIMENT_SEEN=label),
                                 check=True,capture_output=True,timeout=50)
                self.assertEqual(p.stdout,b"set exercise passed\n")
                if label=="count":
                    stats,err=v.SPEC.counters(p.stderr)
                    self.assertEqual(err,b"")
                    self.assertEqual(stats["adds"],3366048)
                    self.assertGreater(stats["grows"],128)
                else:
                    self.assertEqual(p.stderr,b"")

    def test_each_transition(self):
        order=[v.SPEC.order(i) for i in range(4)]
        self.assertTrue(all(set(row)==set(v.SPEC.sides) for row in zip(*order)))
        self.assertEqual({p for row in order for p in zip(row,row[1:])},
                         {(a,b) for a in v.SPEC.sides for b in v.SPEC.sides if a!=b})

    def test_missing_pair(self):
        for standalone in (False,True):
            doc=read("separate" if standalone else "basic")
            doc["cases"]["main"]["times"][-1]["order"].reverse()
            with self.assertRaises(ValueError),redirect_stdout(io.StringIO()):
                v.timing(doc,standalone)

    def test_unobserved_control(self):
        doc=read("gnu")
        case=doc["cases"]["cpp2a/consteval-prop11.C"]
        for k in ("obj","deps","stderr","status"):
            rows=copy.deepcopy(case["products"])
            rows["both"][k]="c"*64
            with self.subTest(k=k),self.assertRaises(ValueError):
                v.products(rows,rows.keys(),case)

    def test_inconsistent_counts(self):
        x=read("basic")["cases"]["lexer"]["counters"]
        x["duplicates"]=x["adds"]+1
        with self.assertRaises(ValueError):
            v.counters(x)

    def test_flags(self):
        self.assertIn("-fopenmp",v.g.flags("igcc/private.C"))
        self.assertIn("-freflection",v.g.flags("reflect/init4.C"))
        for k in ("../cpp2a/consteval1.C","/delayedfold/w.C","cpp2a/consteval1.C\n"):
            with self.assertRaises(ValueError):
                v.g.flags(k)


if __name__=="__main__":
    unittest.main()
