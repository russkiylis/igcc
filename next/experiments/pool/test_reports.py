#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Damage one field at a time in the small recorded screen."""
from copy import deepcopy
import gzip
import json
from unittest import TestCase, main
import verify_pool as v
import pairs


class Observations(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads(gzip.decompress((v.RESULTS/"screen.json.gz").read_bytes()))

    def setUp(self):
        self.d = deepcopy(self.raw)
        self.trial = self.d["runs"][1]
        self.e = self.trial["report"]["steps"]

    def reject(self):
        with self.assertRaises(ValueError):
            v.validate(self.d,"screen")

    def test_original(self):
        v.validate(self.d,"screen")

    def test_order(self):
        self.d["runs"].reverse()
        self.reject()

    def test_stale_artifact(self):
        history = self.d["products"]
        history[1]["binary"] = history[0]["binary"]
        self.reject()

    def test_wrong_input(self):
        step = self.trial["steps"][2]
        step["products"] = self.trial["steps"][1]["products"]
        self.reject()

    def test_valid_but_unrelated_object(self):
        table = self.d["products"][1]["objects"]
        self.e[1]["events"][0]["object"] = next(row["obj"] for k,row in table.items()
                                                 if not k.endswith("/main.cpp.o"))
        self.reject()

    def test_drop_residency(self):
        self.trial["steps"][1]["idle"]["pss_kib"] = 0
        self.reject()

    def test_extra_parallelism(self):
        self.trial["report"]["jobs"] = 4
        self.reject()

    def test_move_resident_state(self):
        self.e[5]["events"][0]["slot"] = self.e[4]["events"][0]["slot"]
        self.reject()

    def test_lie_about_checks(self):
        self.e[1]["verified"] = 1
        self.reject()

    def test_qt_archive(self):
        self.assertEqual(pairs.run()[1],"dbbdecb07a8bc06cb88a648f148f4b6f4d33fd3107dcf91211737c9361a1cfe2")

    def test_interval_math(self):
        self.assertEqual(pairs.timing([(1,5),(5,6)]),(0,0))
        self.assertEqual(pairs.timing([(3,5),(1,7)]),(2,0))
        self.assertEqual(pairs.timing([(3,8),(1,5)]),(2,0))
        self.assertEqual(pairs.timing([(12,15),(0,4)]),(0,8))
        with self.assertRaises(ValueError):
            pairs.timing([(12,15),(9,4)])


if __name__ == "__main__":
    main()
