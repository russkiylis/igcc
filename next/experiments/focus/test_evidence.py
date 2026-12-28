#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Negative controls for the focus reports. These tests use no Qt installation."""
from copy import deepcopy
import json
import unittest

import verify_focus as f
import verify_tasks as tasks
from qt_tasks import expected, test_cases as parse_cases


class Reports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        info = json.loads((f.audit.RESULTS/"identity.json").read_text())
        cls.timing = f.read("timing", info)
        cls.checked = f.read("checked", info)
        cls.concurrent = f.read("tasks", info)
        cls.extra = f.read("tasks-checked", info)

    def test_original_measurements(self):
        files = json.loads((f.RESULTS/"digests.json").read_text())
        self.assertEqual(len(files), 8)
        self.assertEqual(files, {p.name:f.digest(f.gzip.decompress(p.read_bytes()))
                                 for p in f.RESULTS.glob("*.json.gz")})

    def test_all_positive(self):
        for data, checked in ((self.timing, False), (self.checked, True)):
            f.verify(data, self.checked["edits"], checked, "lean")
        self.assertEqual(tasks.verify(self.concurrent, False), 828)
        self.assertEqual(tasks.verify(self.extra, True), 92)

    def test_reject_missing_first_edit_or_link_time(self):
        for mutate in (lambda r:r["steps"].pop(0), lambda r:r["steps"][0].update(ns=1),
                       lambda r:r["steps"][0]["ninja"]["edges"].update(link=0),
                       lambda r:r["steps"][-1].update(products=r["steps"][0]["products"])):
            data = deepcopy(self.timing)
            mutate(data["runs"][0])
            with self.assertRaises(ValueError):
                f.verify(data, self.checked["edits"], False, "lean")

    def test_setup_and_validation(self):
        for mutate in (lambda r:r["steps"][0].update(reused=1),
                       lambda r:r["steps"][0]["events"][0].pop("setup_ns"),
                       lambda r:r["steps"][1].update(verified=0),
                       lambda r:r["steps"][0]["events"][0].update(prefix_bytes=1)):
            data = deepcopy(self.checked)
            mutate(data["runs"][0]["report"])
            with self.assertRaises(ValueError):
                f.verify(data, self.checked["edits"], True, "lean")

    def test_debug_cannot_reuse_lean_report(self):
        with self.assertRaises(ValueError):
            f.verify(self.timing, self.checked["edits"], False, "debug")

    def test_reject_stale_moc_object_or_test_results(self):
        for change in ("moc", "binary", "tests", "objects"):
            data = deepcopy(self.concurrent)
            prev, last = data["products"][-2:]
            last[change] = prev[change]
            with self.assertRaises(ValueError):
                tasks.verify(data, False)

    def test_unexpected_dependency(self):
        data = deepcopy(self.extra)
        target = next(iter(data["products"][0]["objects"]))
        data["products"][0]["objects"][target]["deps"] = "f"*64
        with self.assertRaises(ValueError):
            tasks.verify(data, True)

    def test_qttest_parser(self):
        body = '<TestCase name="tst_QtConcurrentTask"><Environment><QtVersion>6.8.2</QtVersion></Environment>'
        for name,n in expected(True).items():
            body += f'<TestFunction name="{name}">' + n*'<Incident type="pass"/>' + '</TestFunction>'
        body += '</TestCase>'
        self.assertEqual(parse_cases(body, True), expected(True))
        with self.assertRaises(ValueError):
            parse_cases(body, False)
        for xml in (body.replace("6.8.2", "6.8.1"), body.replace("pass", "skip", 1),
                    body.replace("pass", "fail", 1), body.replace("extraTask", "aliased"),
                    body.replace('<Incident type="pass"/>', "", 1)):
            with self.assertRaises(ValueError):
                parse_cases(xml, True)


if __name__ == "__main__":
    unittest.main()
