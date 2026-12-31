# SPDX-License-Identifier: GPL-3.0-or-later
from itertools import combinations
from collections import Counter
import json
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent


class SavedResults(unittest.TestCase):
    def validate(self,name,expected):
        report = json.loads((HERE/name).read_bytes())
        n,original,paths,masks,edits,verified,members = report
        self.assertEqual((n,original,paths,masks,members),(47,47,7533,132,47))
        self.assertEqual([count for count,_ in edits],expected)
        self.assertEqual(verified,expected[-1])
        for count,histogram in edits:
            # Each primary belongs to a single command on this fixture.
            cases = Counter(count-int(a<count)-int(b<count) for a,b in combinations(range(n),2))
            self.assertEqual(histogram,[[k,v] for k,v in sorted(cases.items())])

    def test_datestring(self):
        data = json.loads((HERE.parents[1]/"featureindex/results.json").read_bytes())
        checks = [r[0] for g in data for key,r in zip(g["edits"],g["cases"],strict=True)
                  if key=="QT_FEATURE_datestring"]
        self.assertEqual(set(checks),{41})
        self.validate("v3.json",[41])

    def test_secondary(self):
        data = json.loads((HERE.parents[1]/"featureindex/results.json").read_bytes())
        batch, = [g for g in data if len(g["edits"])==5]
        self.validate("v2.json",[row[0] for row in batch["cases"]])


if __name__=="__main__":
    unittest.main()
