#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
from pathlib import Path
import unittest

from generate import early, render
from study import BINS, CASES, FIELDS, FORMS, SIZES, parse, totals, validate

DATA = json.loads(Path(__file__).with_name("mac.json").read_bytes())


class BindingCounts(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("GCC16_SOURCE"), "requires GCC 16.2 source tree")
    def test_source(self):
        raw = (Path(os.environ["GCC16_SOURCE"])/early.UNIT).read_bytes()
        self.assertEqual(render(raw, True), raw.decode())
        trial = render(raw)
        self.assertEqual(trial.count("lookup_member ("), raw.count(b"lookup_member ("))
        self.assertEqual(trial.count("igcc_absent = true;"), 1)
        start = trial.index("igcc_absent = true;")
        end = trial.index("igcc_active = igcc_saved;", start)
        self.assertEqual(trial[start:end].count("lookup_member ("), 2)
        self.assertNotIn("return ", trial[start:end])

    def test_decline(self):
        with self.assertRaises(ValueError):
            render(b"other")
        row = DATA["units"]["state"]
        tokens = [str(row[k]) for k in FIELDS+BINS]
        self.assertEqual(parse([tokens]), row)
        for malformed in ([], [tokens,tokens], [tokens[:-1]]):
            with self.assertRaises(ValueError):
                parse(malformed)
        with self.assertRaises(ValueError):
            validate(dict(row,mismatch=1))
        with self.assertRaises(ValueError):
            validate(dict(row,empty=row["empty"]+1))

    def test_qt(self):
        self.assertEqual(len(DATA["units"]), len(CASES)+2*len(FORMS)*len(SIZES))
        q = totals(DATA)
        self.assertEqual(q["avoided_searches"], 1537600)
        self.assertEqual(q["fewer_visits"], 15711203)
        self.assertEqual(q["old_methods"], q["proof_methods"])
        first = totals(DATA, ("state","image","instance"))
        self.assertEqual(first["avoided_searches"], 489198)
        self.assertEqual(first["fewer_visits"], 4468791)

    def test_size_and_inheritance(self):
        for kind in FORMS:
            for n in SIZES:
                flat = totals(DATA, [f"{kind}-flat-{n}"])
                derived = totals(DATA, [f"{kind}-derived-{n}"])
                steps = n*(n+1)//2 * (2 if kind=="methods" else 1)
                self.assertEqual(flat["fewer_visits"], steps)
                self.assertEqual(flat["old_fields"], 2*flat["proof_fields"])
                self.assertEqual(flat["old_methods"], flat["proof_methods"])
                self.assertEqual(derived["fewer_visits"], 0)
                self.assertEqual(derived["hits"], 1)
                self.assertEqual(derived["bases"], 1+n*(2 if kind=="methods" else 1))


if __name__ == "__main__":
    unittest.main()
