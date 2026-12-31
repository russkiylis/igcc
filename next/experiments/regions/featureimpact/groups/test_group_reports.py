# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
import json
from pathlib import Path
import unittest

import study_groups as s
import transport

HERE = Path(__file__).resolve().parent


class Reports(unittest.TestCase):
    def test_complete_reports(self):
        first,second = [json.loads((HERE/name).read_bytes()) for name in ("mac.json","repeat.json")]
        for data in first,second:
            s.validate(data)
            self.assertEqual(len(data["ns"]),10)
        for key in first.keys()-{"ns","median_ns","median_ratio"}:
            self.assertEqual(first[key],second[key])
        control = json.loads((HERE/"transport.json").read_bytes())
        expected = dict(ns=control["ns"],**{k:first[k] for k in ("paths","groups","parent")},
                        **transport.summarize(control["ns"]))
        self.assertEqual(control,expected)
        self.assertEqual([transport.ORDER.count(p) for p in set(transport.ORDER)],[2]*6)

    def test_reject_incomplete(self):
        first = json.loads((HERE/"mac.json").read_bytes())
        for key,value in (("groups",120),("response",[65,0]),("parent",""),("format",True),
                          ("ns",first["ns"][:-1]),("median_ns",[0,0]),("median_ratio",0)):
            changed = deepcopy(first)
            changed[key] = value
            with self.assertRaises(ValueError):
                s.validate(changed)


if __name__=="__main__":
    unittest.main()
