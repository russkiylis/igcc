# SPDX-License-Identifier: GPL-3.0-or-later
from unittest import TestCase

import verify


class Evidence(TestCase):
    def test_records(self):
        for name in verify.RUNS:
            rows = verify.lua(name, verify.load(name))
            verify.summary(rows)
        verify.linked(verify.load("linked"))

    def test_swapped_controls(self):
        data = verify.load("installed")
        data["images"]["base"] = verify.POST[0]
        with self.assertRaises(ValueError):
            verify.lua("installed", data)
        rows = verify.load("linked")
        rows[0]["control"] = "matched"
        with self.assertRaises(ValueError):
            verify.linked(rows)

    def test_workload_fingerprints(self):
        for key, value in (("inputs", "1" * 64), ("outputs", ""), ("outputs", "x" * 64)):
            with self.subTest(key=key, value=value):
                data = verify.load("linked")
                data[1][key] = value
                with self.assertRaises(ValueError):
                    verify.linked(data)

    def test_order_and_resources(self):
        data = verify.load("untuned")
        data["results"][:2] = data["results"][:2][::-1]
        with self.assertRaises(ValueError):
            verify.lua("untuned", data)
        data = verify.load("installed")
        data["sampled"]["trial"][0] = True
        with self.assertRaises(ValueError):
            verify.lua("installed", data)

    def test_no_truncation_or_bool_durations(self):
        data = verify.load("linked")
        with self.assertRaises(ValueError):
            verify.linked(data[:-1])
        data[0]["pairs"][0][1] = True
        with self.assertRaises(ValueError):
            verify.linked(data)

    def test_ratio_of_medians(self):
        times, savings = verify.summary([[10, 10, 9, 11], [30, 30, 21, 33]])
        self.assertEqual(times[0], 20/1e9)
        self.assertAlmostEqual(savings[0], 0.25)
        self.assertAlmostEqual(savings[1], -0.1)
