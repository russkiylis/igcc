#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
import unittest

import verify_recycle as v


def report(name):
    return v.json.loads(v.gzip.decompress((v.RESULTS/(name+".json.gz")).read_bytes()))


class TestBuffers(unittest.TestCase):
    def test_balanced(self):
        for side in v.SIDES:
            self.assertEqual(sorted(r.index(side) for r in v.ORDERS), [0,1,2,3])
        self.assertEqual(Counter((a,b) for row in v.ORDERS for a,b in zip(row,row[1:])),
                         Counter((a,b) for a in v.SIDES for b in v.SIDES if a!=b))

    def test_check_output(self):
        for key in ("deps","stderr","obj","size"):
            row = report("front")["checks"]["lexer"]
            row["products"]["both"][key] = None
            with self.assertRaisesRegex(ValueError, "different compiler outputs"):
                v.check_item(row,0)

    def test_counter_range(self):
        for counts in ([1,2,3,4], [1,0,2,3], [True,1,2,0], [1,-1,0,0]):
            row = report("front")["checks"]["macro-heavy"]
            row["counters"] = counts
            with self.assertRaisesRegex(ValueError, "impossible recycle count"):
                v.check_item(row,0)

    def test_missing_or_bad_sample(self):
        for edit in (lambda series: series.pop(), lambda series: series[0].update(order=v.ORDERS[1]),
                     lambda series:series[0].update(both=False)):
            data = report("front")
            edit(data["tests"]["lexer-parse"]["times"])
            with self.assertRaises(ValueError), redirect_stdout(StringIO()):
                v.measurements(data, ["pp","parse"], 12)

    def test_errors_are_preserved(self):
        doc = report("edges")
        with redirect_stdout(StringIO()):
            v.stress(doc)
        key = next(k for k,(code,_) in v.cases() if code != 0)
        for product in doc["tests"][key]["products"].values():
            product.update(stderr=v.EMPTY, diagnostic_bytes=0)
        with self.assertRaisesRegex(ValueError, "output sizes"):
            v.stress(doc)

    def test_incorrect_source(self):
        with self.assertRaisesRegex(ValueError,"unmodified GCC"):
            v.generate.generate(v.HERE/"buffers.inc")


if __name__ == "__main__":
    unittest.main()
