# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from itertools import combinations
import json
import unittest

import impact as i


class Masks(unittest.TestCase):
    def setUp(self):
        self.files = {
            "a": {b"/a.cpp",b"/shared.h",b"/left/config.h",b"/missing.inc"},
            "b": {b"/b.cpp",b"/shared.h",b"/right/config.h"},
            "c": {b"/c.cpp",b"/shared.h",b"/left/config.h"},
        }
        self.owners = i.affected(self.files,list(self.files))

    def left(self,*paths,candidates=7,complete=True):
        return i.remaining(self.owners,candidates,paths,complete=complete)

    def test_every_subset_against_slow_scan(self):
        for n in range(len(self.owners)+1):
            for paths in combinations(self.owners,n):
                for mask in range(8):
                    expected = sum(1<<bit for bit,observations in enumerate(self.files.values())
                                   if mask&(1<<bit) and observations.isdisjoint(paths))
                    self.assertEqual(self.left(*paths,candidates=mask),expected)

    def test_extra_source_already_refused(self):
        self.assertEqual(self.left(b"/b.cpp",candidates=5),5)
        self.assertEqual(self.left(b"/c.cpp",candidates=5),1)

    def test_do_not_use_basenames_or_depfiles_alone(self):
        self.assertEqual(self.left(b"/left/config.h"),2)
        self.assertEqual(self.left(b"/right/config.h"),5)
        self.assertEqual(self.left(b"/missing.inc"),6)

    def test_many_aliases_must_be_combined(self):
        # One physical change reported through both link spellings.
        self.assertEqual(self.left(b"/left/config.h",b"/right/config.h"),0)
        self.assertEqual(self.left(b"/left/config.h",complete=False),0)

    def test_group_wide_or_unknown(self):
        self.assertEqual(self.left(),7)
        self.assertEqual(self.left(b"/shared.h"),0)
        self.assertEqual(self.left(b"/untracked"),0)
        self.assertEqual(self.left(b"/b.cpp",complete=1),0)
        self.assertEqual(self.left(b"/a.cpp",b"/a.cpp"),6)
        self.assertEqual(self.left(candidates=0),0)


class Report(unittest.TestCase):
    def test_public_counters(self):
        data = json.loads(i.read(i.HERE/"impact.json")[0])
        self.assertEqual(i.validate(data),data["summary"])
        for mutate in (lambda x:x.update(parent=i.digest(b"wrong")),
                       lambda x:x.update(paths=x["paths"]+1),
                       lambda x:x["tables"]["header"][0].__setitem__(1,3),
                       lambda x:x["summary"]["negative"].update(median=1),
                       lambda x:x.update(private="unexpected")):
            copy = deepcopy(data)
            mutate(copy)
            with self.assertRaises(ValueError):
                i.validate(copy)

    def test_plausible_totals_must_agree_with_independent_report(self):
        data = json.loads(i.read(i.HERE/"impact.json")[0])
        # Move a case to another valid bin and recompute the plausible local
        # summary. The untouched independent featurebatch evidence rejects it.
        rows = data["tables"]["negative"]
        rows[0][2] -= 1
        rows[1][2] += 1
        data["summary"]["negative"] = i.summaries(rows,data["candidates"])
        with self.assertRaisesRegex(ValueError,"archived batch"):
            i.validate(data)


if __name__=="__main__":
    unittest.main()
