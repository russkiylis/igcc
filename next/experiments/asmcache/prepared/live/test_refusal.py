# SPDX-License-Identifier: GPL-3.0-or-later
"""Failures remain failures. Neither a source token, a path nor a diagnostic can be exported."""
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

import live
from boundary import Product
import refusal as log


def report():
    return dict(format=1, accepted=0, revision=1, validated_edits=0, elapsed_to_refusal_ns=20,
                stage=8, reason=1, fallback_ok=1, direct_ns=48, fallback_check_ns=19,
                object_bytes=45, asm_bytes=60)


class Refusal(TestCase):
    def test_ordinary_control_diagnoses_refusals_before_native_work(self):
        def function(symbol, body):
            return (b"\t.text\n\t.type\t"+symbol+b", @function\n"+symbol+b":\n"+body+
                    b"\n\t.size\t"+symbol+b", .-"+symbol+b"\n\t.p2align 4\n")
        a = function(b"secret_function", b"\tnop")
        b = function(b"private", b"\tret")
        gap = b".p2align 3\n"*8000
        text = b".begin\n"+a+gap+b+b".end\n"
        index = [(7, 7+len(a)), (7+len(a+gap), 7+len(a+gap+b))]
        anchor = SimpleNamespace(assembly=text, index=index)
        changed = text.replace(b"nop", b"pause\n\tnop").replace(b"\tret", b"\tint3")
        info = log.ordinary(anchor, changed)
        self.assertEqual(info["ordinary_covered"], 1)
        self.assertEqual(info["ordinary_bodies"], 2)
        self.assertEqual(info["ordinary_first_body"], 1)
        self.assertEqual(info["ordinary_last_body"], 2)
        self.assertEqual(info["ordinary_offset"], text.index(b"nop"))
        self.assertEqual(info["ordinary_body_offset"], a.index(b"nop"))
        self.assertEqual(info["ordinary_new_span"]-info["ordinary_a_span"], len(changed)-len(text))
        self.assertTrue(all(type(n) is int for n in info.values()))
        self.assertNotIn("secret", log.explain(dict(report(), **info)))
        self.assertEqual(log.ordinary(anchor, text)["ordinary_changed"], 0)
        self.assertEqual(log.ordinary(None, text), {})
        for unsupported in (changed[:-5], changed.replace(b"private", b"other"),
                            changed.replace(gap, gap+b"one byte"), changed[:30], b"",
                            text+b"more", text.replace(b".begin", b".changed")):
            note = log.ordinary(anchor, unsupported)
            self.assertEqual(note["ordinary_covered"], 0)
            self.assertNotIn("ordinary_bodies", note)

    def test_compare_unchanged_edited_and_later_regions(self):
        ordinary = b"prefix-body-then-tail"
        control = Product(0, b"", b"old", b"deps", 1, {})
        stats = dict(new_cut=16, changes=[dict(index=98, trial_start=7, trial_end=11)])
        self.assertEqual(live.match(control, ordinary, control, ordinary, stats)["obj"],
                         control.signatures()["obj"])
        for at, region in ((1, 1), (8, 2), (13, 3), (16, 4)):
            joined = ordinary[:at]+b"Z"+ordinary[at+1:]
            product = Product(0, b"", b"old-short", b"deps", 2, {})
            with self.assertRaises(ValueError) as refusal:
                live.match(control, ordinary, product, joined, stats)
            result = log.summary(refusal.exception, log.Stage.EDIT, None)
            self.assertEqual(result["stage"], log.Stage.CONTROL)
            self.assertEqual(result["difference_offset"], at)
            self.assertEqual(result["difference_region"], region)
            self.assertEqual(result["object_offset"], 3)
            self.assertEqual(result["assembly_diff"], 1)
            self.assertEqual(result.get("changed_body"), 98 if region == 2 else None)
            self.assertEqual(result.get("body_offset"), 1 if region == 2 else None)
        self.assertEqual(log.offset(b"x"*180000, b"x"*150000), 150000)

    def test_only_fixed_counts_survive(self):
        private = "private-example.cpp"
        owner = SimpleNamespace(decline_phase=log.Stage.PROOF,
                                decline_info=dict(first_body=20, probe_sites=0, private=9, secret=private))
        value = log.summary(ValueError(private), log.Stage.EDIT, owner)
        self.assertEqual(value, dict(stage=10, reason=0, first_body=20, probe_sites=0))
        self.assertEqual(log.worker(125, b"igcc experiment refused at 8: boolean shape\n"),
                         dict(worker_status=125, worker_frame=8, worker_gate=9))
        self.assertEqual(log.worker(125, b"/private/path\n"), dict(worker_status=125))
        self.assertEqual(log.rollback(dict(frame=5, failed_at=7, reason="new_case")), dict(worker_frame=7))
        detail = log.suffix(dict(first=dict(index=9, expected=private, expected_bytes=31, actual_bytes=32),
                                 differences={"label-change":2}), dict(first=None, differences={}))
        self.assertEqual(detail, dict(body_count=2, first_bad_body=9, gap_count=0, body_expected_bytes=31,
                                      body_observed_bytes=32))
        typed = log.suffix(dict(first=None, differences={"section-text":7, "L-L":2}),
                           dict(first=None, differences={"end-section":3}, counts={"extra_section":2}))
        self.assertEqual((typed["body_kind_count"], log.KINDS[typed["body_kind_a"]],
                          log.KINDS[typed["body_kind_new"]]), (7, "section", "text"))
        self.assertEqual((typed["gap_kind_count"], log.KINDS[typed["gap_kind_a"]],
                          typed["gap_extra_section"]), (3, "end", 2))
        error = ValueError("worker failed")
        log.annotate(error, log.Stage.NATIVE, lambda: 1/0)
        self.assertEqual(log.summary(error, log.Stage.EDIT, None)["stage"], 7)

    def test_cli_only_accepts_a_canonical_numeric_refusal(self):
        doc = report()
        self.assertIn("B ·", log.explain(doc))
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"declined.json"
            command = [sys.executable, "-B", "-Werror", log.__file__, path, "--ru"]
            path.write_bytes(live.canonical(doc))
            good = run(command, capture_output=True, check=True)
            self.assertIn("Обычный GCC", good.stdout.decode())
            for blob in (live.canonical(dict(doc, accepted=1)), live.canonical(dict(doc, extra="SECRET")),
                         live.canonical(dict(doc, worker_gate=True)), b'{"stage":2,"stage":1}\n'):
                path.write_bytes(blob)
                bad = run(command, capture_output=True)
                self.assertEqual(bad.returncode, 2)
                self.assertNotIn(b"SECRET", bad.stdout+bad.stderr)
        for key in ("asm_bytes", "object_bytes", "direct_ns", "fallback_check_ns"):
            doc.pop(key)
        doc.update(fallback_ok=0, fallback_elapsed_ns=20)
        self.assertIn("не прошла", log.explain(doc, True))
