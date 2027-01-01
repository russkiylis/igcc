# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from unittest import TestCase
import verify_results as verifier


class Numeric(TestCase):
    def setUp(self):
        self.data = verifier.load(verifier.DEFAULT, verifier.PIN)

    def test_public_pair(self):
        left, right = self.data["reports"]
        self.assertEqual([left["net_saved_ns"], right["net_saved_ns"]], [5605542863, 6065713029])
        self.assertEqual(right["warm_saved_ns"], 10419182772)

    def test_public_after_ipa(self):
        data = verifier.load(verifier.LATE, verifier.LATE_PIN)
        item, = data["reports"]
        self.assertEqual((item["allowed"], item["candidates"]), (5, 20))
        self.assertEqual((item["candidate_ns"], item["direct_ns"]), (40544773008, 63306470670))
        self.assertEqual((item["warm_ns"], item["warm_direct_ns"]), (14401050873, 42208970230))
        self.assertEqual((item["setup_ns"], item["warm_saved_ns"]), (26143722135, 27807919357))
        self.assertEqual([r["total_ns"] for r in item["rows"]], [7196092333, 7204958540])
        for row in item["rows"]:
            self.assertEqual((row["through"], row["skipped"], row["retained"]), (901, 26257, 3548))
        for key, value in (("allowed", 21), ("catalog_ns", 0), ("prefix_probe", 1),
                           ("post_ipa", False), ("net_saved_ns", 1), ("to_first_expand_ns", 1 << 40)):
            changed = deepcopy(data)
            changed["reports"][0][key] = value
            with self.assertRaises(ValueError):
                verifier.verify(changed)
        for key, value in (("probe_ns", 2200000000), ("sites", 2), ("backend_ns", 0),
                           ("prepare_edits_ns", 900000000), ("compiler_output", 0)):
            changed = deepcopy(data)
            changed["reports"][0]["rows"][0][key] = value
            with self.assertRaises(ValueError):
                verifier.verify(changed)
        with self.assertRaises(ValueError):
            verifier.load(verifier.LATE, verifier.PIN)

    def test_public_prefix(self):
        data = verifier.load(verifier.PREFIX, verifier.PREFIX_PIN)
        item, = data["reports"]
        self.assertEqual((item["prefix_probe"], item["header_tokens"]), (1, 1203094))
        self.assertEqual((item["candidate_ns"], item["direct_ns"]), (39751852925, 63286463119))
        self.assertEqual((item["warm_ns"], item["warm_direct_ns"]), (11765195914, 42172468873))
        self.assertEqual((item["setup_ns"], item["warm_saved_ns"]), (27986657011, 30407272959))
        self.assertEqual([r["probe_ns"] for r in item["rows"]], [462711857, 485966016])
        for key, value in (("header_tokens", 1203093), ("header_ns", item["to_first_expand_ns"]+1),
                           ("inspector_ns", 0), ("inspector_kib", "0"), ("prefix_probe", 0)):
            changed = deepcopy(data)
            changed["reports"][0][key] = value
            with self.assertRaises(ValueError):
                verifier.verify(changed)
        item["inspector_overlap_ns"] = item["inspector_ns"]
        verifier.verify(data)
        item["inspector_overlap_ns"] += 1
        with self.assertRaises(ValueError):
            verifier.verify(data)

    def test_parallel_checks(self):
        data = verifier.load(verifier.PREFIX, verifier.PREFIX_PIN)
        item, = data["reports"]
        item["parallel_checks"] = 1
        with self.assertRaises(ValueError):
            verifier.verify(data)
        for row in item["rows"]:
            row.update(input_headers_ns=25, input_snapshot_ns=20, input_wait_ns=10, input_shared_ns=30,
                       output_headers_ns=22, output_snapshot_ns=19, output_shared_ns=26)
        verifier.verify(data)
        for key, value in (("input_wait_ns", 1 << 39), ("input_shared_ns", 46),
                           ("output_headers_ns", 0), ("output_shared_ns", 42)):
            changed = deepcopy(data)
            changed["reports"][0]["rows"][0][key] = value
            with self.assertRaises(ValueError):
                verifier.verify(changed)

    def test_public_equalities(self):
        data = verifier.load(verifier.BOOLEAN, verifier.BOOLEAN_PIN)
        item, = data["reports"]
        self.assertEqual((item["post_ipa"], item["prefix_probe"], item["boolean_line"]), (1, 0, 101))
        self.assertEqual((item["candidates"], item["allowed"], item["boolean_sites"]), (73, 58, 53))
        self.assertEqual((item["warm_ns"], item["warm_direct_ns"]), (14234098676, 42240558908))
        self.assertEqual((item["candidate_ns"], item["direct_ns"]), (40417981438, 63319484887))
        self.assertEqual([(r["through"], r["skipped"], r["retained"]) for r in item["rows"]],
                         [(566, 26529, 3611), (901, 26257, 3548)])
        for key, value in (("boolean_line", 403), ("boolean_line", 739), ("boolean_sites", 0),
                           ("boolean_sites", 58), ("boolean_line", True), ("allowed", 74)):
            changed = deepcopy(data)
            changed["reports"][0][key] = value
            with self.assertRaises(ValueError):
                verifier.verify(changed)

    def test_reject_annotation_and_changed_counts(self):
        for key, value in (("path", 123), ("plugin_ns", "1"), ("fresh", True), ("direct_ns", 1),
                           ("plan_bytes", 40), ("candidate_ns", 1), ("setup_ns", 1)):
            changed = deepcopy(self.data)
            changed["reports"][1][key] = value
            with self.assertRaises(ValueError):
                verifier.verify(changed)
        for key in ("through", "skipped", "retained", "overlap_ns", "control_first", "prep_ns"):
            changed = deepcopy(self.data)
            changed["reports"][0]["rows"][1][key] += 1
            with self.assertRaises(ValueError):
                verifier.verify(changed)
        with self.assertRaises(ValueError):
            verifier.load(verifier.DEFAULT, "f"*64)

    def test_repetition_is_extra_evidence(self):
        self.data["rerun"] = 1
        for item in self.data["reports"]:
            item["repeat"] = deepcopy(item)
        verifier.verify(self.data)
        self.data["reports"][0]["repeat"]["fast_scan"] = 1
        with self.assertRaises(ValueError):
            verifier.verify(self.data)

    def test_late_evidence(self):
        trial = self.data["reports"][1]
        trial.pop("tokens")
        trial.update(post_ipa=1, prefix_probe=0, to_first_expand_ns=trial.pop("parse_ns"), preamble_bytes=0,
                     catalog_ns=15, candidates=4, allowed=2, foreign=1, derived=0)
        for row in trial["rows"]:
            row.update(probe_ns=1, backend_ns=1, prepare_edits_ns=1, sites=row["edits"])
        verifier.verify(self.data)
        trial.update(boolean_line=101, boolean_sites=1)
        verifier.verify(self.data)
        trial["boolean_sites"] = trial["allowed"]
        with self.assertRaises(ValueError):
            verifier.verify(self.data)
        trial["boolean_sites"] = 1
        trial.update(prefix_probe=1, header_ns=10, header_tokens=1203094,
                     header_kib=1, inspector_ns=100, inspector_kib=3)
        for row in trial["rows"]:
            row.update(inspect_kib=1, inspect_faults=0)
        verifier.verify(self.data)
        trial["rows"][1]["sites"] = 1
        with self.assertRaises(ValueError):
            verifier.verify(self.data)
