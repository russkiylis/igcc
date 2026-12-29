#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the two-word lookup and reject altered timings and outputs."""
from copy import deepcopy
import gzip
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, main

from ira import HERE, generate, once
from verify_ira import COST, RESULTS, TESTS, branches, clocks, counts, outputs


class TestIRA(TestCase):
    def test_cache_keys(self):
        with TemporaryDirectory() as temp:
            exe=Path(temp)/"test"
            subprocess.run(["c++","-std=c++17","-Wall","-Wextra","-Werror","-O2",HERE/"exercise.cc",
                            "-o",exe],check=True)
            modes=set(s for spec in TESTS.values() for s in spec.sides)|{"count"}
            for side in sorted(modes):
                with self.subTest(side=side):
                    res=subprocess.run([exe],capture_output=True,check=True,
                                       env=dict(os.environ,IGCC_EXPERIMENT_IRA=side))
                    self.assertEqual(res.stdout,b"IRA lookup checks passed\n")
                    if side=="count":
                        stats,rest=COST.counters(res.stderr)
                        self.assertEqual((stats["restricted"],stats["saved"]),(192200,153600))
                        self.assertFalse(rest)
                    else:
                        self.assertFalse(res.stderr)

    def test_reject_ambiguous_changes(self):
        for data in ("","aa"):
            with self.assertRaises(ValueError):
                once(data,"a","b")
        with self.assertRaises(ValueError):
            generate(b"other version")

    def test_extra_coverage(self):
        info=json.loads((RESULTS/"identity.json").read_text())
        doc=json.loads(gzip.decompress((RESULTS/"cover.json.gz").read_bytes()))
        branches(doc,info)
        bad=deepcopy(doc)
        bad["cases"]["debug"]["counts"]["skipped_blocks"]=0
        with self.assertRaises(ValueError):
            branches(bad,info)
        doc["cases"]["debug"]["exits"]["count"][1]=0
        with self.assertRaises(ValueError):
            branches(doc,info)

    def test_records(self):
        for mode,spec in TESTS.items():
            d=json.loads(gzip.decompress((RESULTS/(mode+".json.gz")).read_bytes()))
            item=d["cases"]["tasks"]
            rows=item["times"]
            clocks(rows,spec,d["rounds"])
            wrong=deepcopy(rows)
            wrong[0]["order"].reverse()
            with self.assertRaises(ValueError):
                clocks(wrong,spec,d["rounds"])
            rows[0]["normal"]["wall"]=0
            with self.assertRaises(ValueError):
                clocks(rows,spec,d["rounds"])
            counters=item["counters"]
            counts(counters)
            counters["saved"]=counters["restricted"]+1
            with self.assertRaises(ValueError):
                counts(counters)
            products=item["products"]
            outputs(products,spec.sides)
            products["count"]["deps"]="0"*64
            with self.assertRaises(ValueError):
                outputs(products,spec.sides)


if __name__=="__main__":
    main()
