#!/usr/bin/env python3
"""Offline release checks for the Qt pilot, including both ARM trials."""
from copy import deepcopy
import json
from pathlib import Path
import runpy
import unittest

if __package__:
    from . import qt_report as q
else:
    import qt_report as q


RECORDS = {
    "intel/qt-pilot040.json": ("a181e0ac3f5ffee25b159f95b84c6977af796f3b8b74a95009af02e88cc81d10",
                               "x86_64", 2, 1, 1.19230, 1.19738, 2, 4),
    "arm64/qt-pilot040.json": ("32790904f3cfb431cedd6edd7192362d197b3e48acc39eec91261fb0e52c1c8f",
                               "aarch64", 4, 1, 1.17518, 0.65829, 2, 2),
    "arm64/qt-pilot040-balanced.json": ("bc55e1f6c45c459458a7b3af03896eaabb224935f952ded95d8a69ae7aa67544",
                                        "aarch64", 4, 4, 0.75165, 1.14509, 0, 8),
}
BALANCED = q.RELEASE/"arm64/qt-pilot040-balanced.json"


class TrialReport(unittest.TestCase):
    def test_recordings(self):
        for name, record in RECORDS.items():
            with self.subTest(name=name):
                sha, machine, jobs, rounds, clean, new, clean_wins, new_wins = record
                raw = (q.RELEASE/name).read_bytes()
                self.assertNotRegex(raw, rb"[/\\@]|(?:\d+\.){3}\d+")
                result = q.analyze(raw)
                self.assertEqual(result["sha256"], sha)
                self.assertEqual((result["machine"], result["jobs"], result["header_rounds"]),
                                 (machine, jobs, rounds))
                for key, speedup, wins in (("clean", clean, clean_wins), ("new", new, new_wins)):
                    self.assertEqual(round(result[key]["speedup"], 5), speedup)
                    self.assertEqual(result[key]["wins"], wins)
                for side in q.SIDES:
                    self.assertEqual(result["cache"][side], dict(cache_miss=41+20*rounds,
                                     direct_cache_hit=1, preprocessed_cache_hit=0))
                self.assertEqual(result["new"]["pairs"], 2+2*rounds)

    def test_influence_of_one_public_header_pair(self):
        result = q.analyze(BALANCED.read_bytes())
        self.assertAlmostEqual(result["first_four_edits"]["speedup"], 1.00256, 5)
        self.assertAlmostEqual(result["new"]["paired_speedup_median"], 1.02558, 5)
        sensitivity = result["sensitivity"]
        self.assertEqual(sensitivity["largest_abs_gap_pair"], 13)
        self.assertAlmostEqual(sensitivity["gap_ms"], 18692.7522)
        self.assertAlmostEqual(sensitivity["gap_fraction"], 0.854153, 6)
        self.assertAlmostEqual(sensitivity["without_largest"], 1.02573, 5)
        for kind in ("private", "public"):
            for side in q.SIDES:
                self.assertEqual(result["by_kind"][kind]["first"][side]["pairs"], 2)
        self.assertAlmostEqual(result["by_kind"]["private"]["sensitivity"]["without_largest"], 0.98913, 5)
        self.assertAlmostEqual(result["by_kind"]["public"]["sensitivity"]["without_largest"], 1.00969, 5)

    def test_two_round_plan_and_non_fixed_job_count(self):
        data = json.loads(BALANCED.read_bytes())
        data["pairs"] = data["pairs"][:10]
        data["jobs"] = 6
        launcher = runpy.run_path(str(Path(__file__).with_name("igcc-pilot")))
        data["summary"] = launcher["summary"](data["pairs"])
        self.assertEqual(q.verify(data), 2)
        self.assertEqual(q.analyze(json.dumps(data).encode())["new"]["pairs"], 6)

    def test_reject_mislabeled_work_extra_fields_and_damaged_timings(self):
        original = json.loads(BALANCED.read_bytes())
        for path, value in [
            (("pairs", 6, "first"), "igcc"), (("pairs", 6, "changed_files"), 1),
            (("pairs", 6, "speedup"), 1), (("summary", "new", "speedup"), 1),
            (("pairs", 5, "gcc", "cpu_ms"), float("inf")),
            (("pairs", 0, "igcc", "configure_ms"), -1),
            (("pairs", 3, "igcc", "cache", "direct_cache_hit"), 2),
            (("pairs", 5, "gcc", "cache", "cache_miss"), 5),
            (("pairs", 1, "igcc", "unknown"), "local detail"), (("versions", "gcc"), "other"),
        ]:
            with self.subTest(path=path):
                doc = deepcopy(original)
                node = doc
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = value
                with self.assertRaises(ValueError):
                    q.verify(doc)
        with self.assertRaisesRegex(ValueError, "duplicate JSON field"):
            q.analyze(b'{"jobs":4,"jobs":3}')

    def test_unchanged_control_does_not_invent_an_outlier_share(self):
        row = {"gcc": {"wall_ms": 1, "cpu_ms": 1}, "igcc": {"wall_ms": 1, "cpu_ms": 1}}
        self.assertIsNone(q.sensitivity([(1, row), (2, row)])["gap_fraction"])


if __name__ == "__main__":
    unittest.main()
