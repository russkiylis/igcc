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

    def test_public_stream(self):
        data = verifier.load(verifier.STREAM, verifier.STREAM_PIN)
        item, = data["reports"]
        self.assertEqual((item["candidate_ns"], item["direct_ns"]), (35538634602, 63561915382))
        self.assertEqual((item["warm_ns"], item["warm_direct_ns"]), (9975368549, 42360335334))
        self.assertEqual((item["setup_ns"], item["warm_saved_ns"]), (25563266053, 32384966785))
        self.assertEqual((item["stream_bytes"], item["omitted_reads"]), (80222815, 846))
        for row in item["rows"]:
            self.assertEqual((row["through"], row["skipped"], row["retained"]), (901, 27089, 2716))
        for key, value in (("stream_overlap_ns", item["stream_overlap_ns"]-1),
                           ("initial_overlap_ns", item["initial_overlap_ns"]+1),
                           ("stream_bytes", item["stream_bytes"]+1), ("early_bytes", item["stream_bytes"]+1),
                           ("parallel_checks", 0), ("inspector_overlap_ns", item["inspector_ns"]+1),
                           ("omitted_reads", 0)):
            changed = deepcopy(data)
            changed["reports"][0][key] = value
            with self.assertRaises(ValueError, msg=key):
                verifier.verify(changed)
        for key in ("input_shared_ns", "output_shared_ns"):
            changed = deepcopy(data)
            changed["reports"][0]["rows"][0][key] = item["candidate_ns"]
            with self.assertRaises(ValueError, msg=key):
                verifier.verify(changed)

    def test_public_exception_counter(self):
        data = verifier.load(verifier.EH, verifier.EH_PIN)
        item, = data["reports"]
        self.assertEqual((item["candidate_ns"], item["direct_ns"]), (32531497680, 63453501615))
        self.assertEqual((item["warm_ns"], item["warm_direct_ns"]), (6920275040, 42300938642))
        self.assertEqual((item["setup_ns"], item["warm_saved_ns"]), (25611222640, 35380663602))
        self.assertEqual((item["counter_bytes"], item["plan_bytes"]), (245648, 368480))
        self.assertEqual((item["omitted_eh"], item["omitted_reads"], item["eh_sites"]), (1340, 1650, 7604))
        for row in item["rows"]:
            self.assertEqual((row["through"], row["skipped"], row["retained"]), (901, 29170, 635))
        for key, value in (("counter_bytes", 245647), ("plan_bytes", 245656), ("omitted_reads", 0),
                           ("omitted_eh", 7605), ("eh_sites", 1339)):
            changed = deepcopy(data)
            changed["reports"][0][key] = value
            with self.assertRaises(ValueError, msg=key):
                verifier.verify(changed)

    def test_exception_counter_both_orders(self):
        data = verifier.load(verifier.EH_REPEAT, verifier.EH_REPEAT_PIN)
        item, = data["reports"]
        self.assertEqual(item["controls"], 5)
        self.assertEqual((item["candidate_ns"], item["direct_ns"]), (39345543295, 105840224763))
        self.assertEqual((item["warm_ns"], item["warm_direct_ns"]), (13788730193, 84657841547))
        self.assertEqual((item["setup_ns"], item["validation_wall_ns"]), (25556813102, 246798684916))
        self.assertEqual([r["edits"] for r in item["rows"]], [1, 2, 2, 1])
        self.assertEqual([r["control_first"] for r in item["rows"]], [0, 1, 0, 1])
        for key, value in (("control_first", 1), ("edits", 1), ("retained", 1)):
            bad = deepcopy(data)
            bad["reports"][0]["rows"][2][key] = value
            with self.assertRaises(ValueError, msg=key):
                verifier.verify(bad)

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

    def test_stream_overlap(self):
        data = verifier.load(verifier.PREFIX, verifier.PREFIX_PIN)
        item, = data["reports"]
        item.update(stream_bytes=item["assembly_bytes"], early_bytes=52, stream_tail_ns=100,
                    stream_start_ns=item["initial_compile_ns"]-100, initial_read_ns=30, initial_check_ns=20,
                    stream_overlap_ns=130, derive_delay_ns=1)
        item["initial_prep_ns"] = item["initial_ns"]-sum(item[k] for k in (
            "initial_compile_ns", "initial_read_ns", "initial_assemble_ns", "derive_ns",
            "initial_check_ns", "initial_save_ns", "initial_scheduler_ns"
        ))+item["initial_overlap_ns"]+item["stream_overlap_ns"]
        verifier.verify(data)
        for key, value in (("early_bytes", 0), ("stream_tail_ns", 0), ("stream_overlap_ns", 131),
                           ("stream_bytes", item["assembly_bytes"]-1), ("initial_prep_ns", 1),
                           ("initial_read_ns", 31), ("derive_delay_ns", item["initial_assemble_ns"])):
            changed = deepcopy(data)
            changed["reports"][0][key] = value
            with self.assertRaises(ValueError):
                verifier.verify(changed)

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

    def test_parked_processes(self):
        data = verifier.load(verifier.PREFIX, verifier.PREFIX_PIN)
        item, = data["reports"]
        item.update(parked_processes=3, parked_rss_kib=490, parked_pss_kib=420,
                    parked_private_kib=320, parked_sample_ns=3)
        verifier.verify(data)
        item.update(shared_header=1, parked_processes=2)
        with self.assertRaises(ValueError):
            verifier.verify(data)
        del item["inspector_ns"], item["inspector_kib"]
        verifier.verify(data)
        for key, value in (("inspector_overlap_ns", 0), ("parked_processes", 3), ("parked_pss_kib", 500),
                           ("parked_private_kib", 430), ("parked_sample_ns", 1 << 42)):
            changed = deepcopy(data)
            changed["reports"][0][key] = value
            with self.assertRaises(ValueError):
                verifier.verify(changed)

    def test_batch_proof(self):
        data = verifier.load(verifier.BOOLEAN, verifier.BOOLEAN_PIN)
        item, = data["reports"]
        item.update(boolean_count=8, parallel_checks=1)
        for i, row in enumerate(item["rows"]):
            row.update(edits=8+i, sites=8+i, functions=1+i,
                       input_headers_ns=25, input_snapshot_ns=20, input_wait_ns=10, input_shared_ns=30,
                       output_headers_ns=22, output_snapshot_ns=19, output_shared_ns=26)
        verifier.verify(data)
        for key, value in (("edits", 1), ("sites", 1), ("functions", 2)):
            changed = deepcopy(data)
            changed["reports"][0]["rows"][0][key] = value
            with self.assertRaises(ValueError):
                verifier.verify(changed)
        for count in (1, 7, 16, True):
            item["boolean_count"] = count
            with self.assertRaises(ValueError):
                verifier.verify(data)

    def test_public_batch(self):
        data = verifier.load(verifier.BATCH, verifier.BATCH_PIN)
        item, = data["reports"]
        self.assertEqual((item["boolean_line"], item["boolean_count"], item["boolean_sites"]), (101, 8, 53))
        self.assertEqual((item["setup_ns"], item["validation_wall_ns"]), (25673362246, 158922380464))
        self.assertEqual((item["candidate_ns"], item["direct_ns"]), (32384698201, 63451850939))
        self.assertEqual((item["warm_ns"], item["warm_direct_ns"]), (6711335955, 42327623267))
        self.assertEqual([(r["sites"], r["functions"], r["through"], r["retained"], r["skipped"])
                          for r in item["rows"]], [(8, 1, 566, 649, 29491), (9, 2, 901, 635, 29170)])
        for key, value in (("sites", 17), ("functions", 1), ("functions", 9), ("edits", 8), ("gaps", 30140)):
            bad = deepcopy(data)
            bad["reports"][0]["rows"][1][key] = value
            with self.assertRaises(ValueError, msg=key):
                verifier.verify(bad)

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
