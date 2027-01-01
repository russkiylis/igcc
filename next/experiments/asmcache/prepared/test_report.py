# SPDX-License-Identifier: GPL-3.0-or-later
"""Timing integrity and numeric export tests without any stored private recording."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

spec = spec_from_file_location("prepared_report", Path(__file__).with_name("report.py"))
r = module_from_spec(spec)
spec.loader.exec_module(r)


def data():
    empty = sha256(b"").hexdigest()
    a = dict(frames=9, direct_ns=20, compile_ns=15, read_ns=2, assemble_ns=2, capture_ns=19,
             prep_ns=1, check_ns=2, save_ns=1, derive_ns=1, total_ns=24, controls_ns=40,
             receipt=dict(obj="a"*64, deps="b"*64, stderr=empty, status=0), seal="a"*64,
             plan="b"*64, context="c"*64, witness="d"*64)
    rows = [dict(edits=i, retained=2, skipped=4, gaps=6, through=3, prep_ns=1, check_ns=1,
                 replay_ns=15, total_ns=17, direct_ns=20, control_first=i == 2, compile_ns=8,
                 assemble_ns=2, join_ns=3, receipt=dict(a["receipt"], obj=str(i)*64, asm="d"*64))
            for i in (1, 2)]
    return dict(format=1, source="a"*64, image="b"*64, plugin_ns=1, baseline=a, rows=rows,
                wall_ns=200, extra="sensitive input")


class Export(TestCase):
    def test_fresh(self):
        doc = data()
        result = r.summarize(doc)
        self.assertEqual((result["candidate_ns"], result["direct_ns"], result["net_saved_ns"]), (59, 60, 1))
        self.assertEqual(result["estimated_break_even_edits"], 2)
        self.assertNotIn("sensitive", json.dumps(result))
        self.assertNotIn("a"*64, json.dumps(result))
        doc["engine_and_plugin_ns"] = doc.pop("plugin_ns")
        doc["parser"] = dict(tokens=20, parent_kib=400, parse_ns=1)
        self.assertEqual(r.summarize(doc)["kind"], 3)

    def test_conflicts(self):
        first = data()
        for key, value in (("skipped", 5), ("through", 1), ("control_first", 0),
                           ("total_ns", 18), ("assemble_ns", 20), ("prep_ns", False)):
            doc = deepcopy(first)
            doc["rows"][0][key] = value
            with self.assertRaises(ValueError):
                r.summarize(doc)
        first["rows"][0]["receipt"]["stderr"] = "0"*64
        with self.assertRaises(ValueError):
            r.summarize(first)

    def test_overlap_is_charged_once(self):
        doc = data()
        doc["engine_and_plugin_ns"] = doc.pop("plugin_ns")
        doc["overlap"] = True
        doc["parser"] = dict(tokens=20, parent_kib=400, parse_ns=1)
        doc["baseline"].update(overlap_ns=1, scheduler_ns=2, total_ns=25)
        for row in doc["rows"]:
            row.update(checkpoint_ns=3, launch_ns=1, after_checkpoint_ns=5, overlap_ns=2)
        result = r.summarize(doc)
        self.assertEqual(result["candidate_ns"], 60)
        self.assertEqual(result["net_saved_ns"], 0)
        doc["rows"][1]["overlap_ns"] = 3
        with self.assertRaises(ValueError):
            r.summarize(doc)

    def test_charge_final_disk_audit(self):
        doc = data()
        doc["engine_and_plugin_ns"] = doc.pop("plugin_ns")
        doc["parser"] = dict(tokens=20, parent_kib=400, parse_ns=1)
        doc["baseline"].update(resident_ns=1, resident_bytes=100, sealed_bytes=60)
        doc["seal_final_ns"] = 3
        result = r.summarize(doc)
        self.assertEqual((result["candidate_ns"], result["net_saved_ns"]), (62, -2))
        for key in ("sealed_bytes", "resident_ns"):
            bad = deepcopy(doc)
            del bad["baseline"][key]
            with self.assertRaises((KeyError, ValueError)):
                r.summarize(bad)
        del doc["seal_final_ns"]
        with self.assertRaises((KeyError, ValueError)):
            r.summarize(doc)

    def test_late_evidence(self):
        doc = data()
        doc["engine_and_plugin_ns"] = doc.pop("plugin_ns")
        doc["post_ipa"] = doc["overlap"] = True
        doc["parser"] = dict(parent_kib=400, to_first_expand_ns=1, preamble_bytes=10,
                             candidates=4, allowed=2, foreign=0, derived=1)
        doc["baseline"].update(resident_ns=1, resident_bytes=100, catalog_ns=1, fast_scan=True,
                               initial_ns=25, total_ns=25, save_ns=2)
        for row in doc["rows"]:
            row.update(checkpoint_ns=3, launch_ns=1, after_checkpoint_ns=5, overlap_ns=2,
                       sites=row["edits"], backend_ns=4, probe_ns=2, prepare_edits_ns=1)
        self.assertEqual(r.summarize(doc)["post_ipa"], 1)
        doc["boolean_line"] = 101
        with self.assertRaises(ValueError):
            r.summarize(doc)
        doc["parser"]["boolean_sites"] = 1
        self.assertEqual(r.summarize(doc)["boolean_line"], 101)
        for line in (True, 403, 739):
            doc["boolean_line"] = line
            with self.assertRaises(ValueError):
                r.summarize(doc)
        del doc["boolean_line"], doc["parser"]["boolean_sites"]
        doc["parallel_checks"] = True
        with self.assertRaises(ValueError):
            r.summarize(doc)
        for row in doc["rows"]:
            row.update(input_headers_ns=2, input_snapshot_ns=1, input_wait_ns=1, input_shared_ns=2,
                       output_headers_ns=1, output_snapshot_ns=1, output_shared_ns=1)
        self.assertEqual(r.summarize(doc)["parallel_checks"], 1)
        for key, value in (("input_wait_ns", 2), ("input_shared_ns", 3),
                           ("output_headers_ns", 2), ("output_snapshot_ns", 0)):
            changed = deepcopy(doc)
            changed["rows"][0][key] = value
            with self.assertRaises(ValueError):
                r.summarize(changed)
        doc["prefix_probe"] = True
        doc["parser"].update(header_ns=1, header_kib=100, header_tokens=80,
                             inspector_kib=101, inspector_ns=1)
        for row in doc["rows"]:
            row.update(inspect_kib=120, inspect_faults=10)
        self.assertEqual(r.summarize(doc)["prefix_probe"], 1)
        doc["parser"]["inspector_overlap_ns"] = 1
        with self.assertRaises(ValueError):
            r.summarize(doc)
        doc["parser"]["to_first_expand_ns"] = 2
        self.assertEqual(r.summarize(doc)["inspector_overlap_ns"], 1)
        for key, val in (("sites", 3), ("probe_ns", 8)):
            bad = deepcopy(doc)
            bad["rows"][0][key] = val
            with self.assertRaises(ValueError):
                r.summarize(bad)

    def test_one_shared_header(self):
        doc = data()
        doc["engine_and_plugin_ns"] = doc.pop("plugin_ns")
        doc.update(post_ipa=True, prefix_probe=True, overlap=True, shared_header=True)
        doc["parser"] = dict(parent_kib=400, to_first_expand_ns=1, preamble_bytes=10, header_ns=1,
                             header_tokens=8, header_kib=90, candidates=5, allowed=2, foreign=0, derived=1,
                             parked_rss_kib=490, parked_pss_kib=420, parked_private_kib=320, parked_processes=2,
                             parked_sample_ns=2)
        doc["baseline"].update(resident_ns=1, resident_bytes=100, catalog_ns=1, fast_scan=True,
                               total_ns=27, save_ns=2, prep_ns=3)
        for row in doc["rows"]:
            row.update(checkpoint_ns=3, launch_ns=1, after_checkpoint_ns=5, overlap_ns=2,
                       sites=row["edits"], backend_ns=4, probe_ns=2, prepare_edits_ns=1,
                       inspect_kib=100, inspect_faults=4)
        result = r.summarize(doc)
        self.assertEqual((result["shared_header"], result["parked_processes"]), (1, 2))
        self.assertNotIn("inspector_ns", result)
        for key, value in (("inspector_ns", 0), ("parked_processes", 3), ("parked_sample_ns", 3),
                           ("parked_pss_kib", 500), ("parked_private_kib", 450)):
            bad = deepcopy(doc)
            bad["parser"][key] = value
            with self.assertRaises(ValueError):
                r.summarize(bad)

    def test_several_lines_in_one_body(self):
        doc = data()
        doc["engine_and_plugin_ns"] = doc.pop("plugin_ns")
        doc.update(post_ipa=True, overlap=True, parallel_checks=True, boolean_line=101, boolean_count=8)
        doc["parser"] = dict(parent_kib=400, to_first_expand_ns=1, preamble_bytes=10,
                             candidates=12, allowed=10, boolean_sites=9, foreign=0, derived=1)
        doc["baseline"].update(resident_ns=1, resident_bytes=100, catalog_ns=1, fast_scan=True,
                               total_ns=25, save_ns=2)
        for i, row in enumerate(doc["rows"]):
            row.update(checkpoint_ns=3, launch_ns=1, after_checkpoint_ns=5, overlap_ns=2,
                       sites=8+i, edits=8+i, batch_frames=[2, 3][:i+1], backend_ns=4, probe_ns=2,
                       prepare_edits_ns=1, input_headers_ns=2, input_snapshot_ns=1, input_wait_ns=1,
                       input_shared_ns=2, output_headers_ns=1, output_snapshot_ns=1, output_shared_ns=1)
        self.assertEqual([x["functions"] for x in r.summarize(doc)["rows"]], [1, 2])
        for key, value in (("sites", 8), ("edits", 2), ("batch_frames", [2, 2]),
                           ("batch_frames", [1, 3]), ("batch_frames", [2, 4])):
            bad = deepcopy(doc)
            bad["rows"][1][key] = value
            with self.assertRaises(ValueError):
                r.summarize(bad)

    def test_streamed_recording(self):
        doc = data()
        doc["engine_and_plugin_ns"] = doc.pop("plugin_ns")
        doc["post_ipa"] = doc["overlap"] = doc["stream_first"] = True
        doc["parser"] = dict(parent_kib=400, to_first_expand_ns=1, preamble_bytes=10,
                             candidates=4, allowed=2, foreign=0, derived=1)
        doc["baseline"].update(resident_ns=1, resident_bytes=100, catalog_ns=1, fast_scan=True,
                               total_ns=26, save_ns=2, assemble_ns=8, stream_start_ns=12, stream_tail_ns=2,
                               stream_overlap_ns=5, overlap_ns=1, derive_delay_ns=1, scheduler_ns=1,
                               stream_bytes=50, early_bytes=44)
        for row in doc["rows"]:
            row.update(checkpoint_ns=3, launch_ns=1, after_checkpoint_ns=5, overlap_ns=2,
                       sites=row["edits"], backend_ns=4, probe_ns=2, prepare_edits_ns=1)
        self.assertEqual(r.summarize(doc)["stream_overlap_ns"], 5)
        for key, value in (("stream_start_ns", 15), ("stream_tail_ns", 8), ("stream_bytes", 30),
                           ("early_bytes", False), ("stream_overlap_ns", 6), ("derive_delay_ns", 3)):
            bad = deepcopy(doc)
            bad["baseline"][key] = value
            with self.assertRaises(ValueError):
                r.summarize(bad)
        del doc["stream_first"]
        with self.assertRaises(ValueError):
            r.summarize(doc)

    def test_smoke_has_no_claim_against_timed_control(self):
        doc = data()
        with TemporaryDirectory() as tmp:
            record = Path(tmp)/"private.json"
            raw = (json.dumps(doc, sort_keys=True, separators=(",", ":"))+"\n").encode()
            record.write_bytes(raw)
            doc.update(recording=sha256(raw).hexdigest(), verified_fresh=False,
                       parser=dict(tokens=20, parent_kib=400, parse_ns=1),
                       setup_ns=4, engine_and_plugin_ns=1)
            del doc["baseline"], doc["plugin_ns"]
            for item in doc["rows"]:
                del item["control_first"], item["direct_ns"]
            result = r.summarize(doc, record)
            self.assertNotIn("direct_ns", result)
            self.assertNotIn("net_saved_ns", result)
            doc["rows"][0]["receipt"]["asm"] = "f"*64
            with self.assertRaises(ValueError):
                r.summarize(doc, record)
