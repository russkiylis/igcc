# SPDX-License-Identifier: GPL-3.0-or-later
"""The actual worker gate must wait for both concurrent checks. Validate again after replay."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic_ns as now
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import parallel_checks as pc
from driver import Job, Product


class ConcurrentChecks(TestCase):
    def test_shared_union(self):
        self.assertEqual(pc.shared((1, 8), (4, 12), (3, 11)), 8)
        self.assertEqual(pc.shared((3, 6), (8, 12), (5, 10)), 3)
        self.assertEqual(pc.shared((1, 2), (13, 14), (3, 11)), 0)
        with self.assertRaises(ValueError):
            pc.shared((3, 2), (4, 7), (3, 11))

    def simulate(self, root, failure, reverse):
        source, edited = b"int a;\n", b"int b;\n"
        job = Job(root, root/"settings.cpp", root, ["-O0"], 1)
        plugin, state = root/"plugin", root/"state"
        plugin.write_bytes(b"plugin")
        state.write_bytes(b"old" if failure != "state" else b"new")
        info = dict(plugin=pc.digest(b"plugin"))
        prep = SimpleNamespace(plan=b"keep", inputs=([], "input"), first=0, keep={3}, profile=info, seal="A")
        anchor = SimpleNamespace(seal="A", index=[(0, 10), (10, 20), (20, 30)], spans=[(1, 1, 1)])
        (root/"selector.bin").write_bytes(prep.plan if failure != "plan" else b"lost")
        self.sent = []
        self.controls = []
        active = [Event(), Event()]
        proof = Event()
        validated = [Event(), Event()]
        checks = [0, 0]
        owner = self

        def check(i):
            checks[i] += 1
            if checks[i] == 1:
                active[i].set()
                owner.assertTrue(proof.wait(2))
                validated[i].set()
            if failure == ("header", "snapshot")[i]+str(checks[i]):
                raise ValueError("validation failure")

        def headers(_):
            check(0)
            return prep.inputs

        def snapshot(*_):
            check(1)
            return anchor

        class Inspector:
            def prepare(self, through):
                start = now()
                self.probe()
                return [(3, 1, 1, through)], now()-start

            def probe(self):
                owner.assertTrue(all(e.wait(2) for e in active))
                proof.set()
                if failure == "source":
                    job.write(source)

        parser = pc.checked_parser(Inspector)()
        parser.trial, parser.state = job, state
        parser.pin = pc.digest(b"old")
        frozen = SimpleNamespace(store=None, anchor=anchor, check=snapshot)
        product = Product(0, b"", b"object", b"dependencies", 21, {})

        def ordinary(_):
            self.controls.append(len(self.sent))
            return product, b"assembly" if failure != "control" else b"other"

        def replay(_job, _plugin, _anchor, _state, through, guarded, mapped):
            self.assertIs(guarded, parser)
            self.assertEqual((through, mapped), (1, {1:[1]}))
            guarded.prepare(through)
            self.assertTrue(all(e.is_set() for e in validated))
            self.sent.append(True)
            for name in ("events", "events.positions", "poisoned.bin"):
                (root/name).write_bytes(b"private")
            if failure == "poststate":
                state.write_bytes(b"new")
            if failure == "postplan":
                (root/"selector.bin").write_bytes(b"new")
            parser.metrics = dict(sites=1)
            values = ("compile_ns", "prepare_ns", "assemble_ns", "checkpoint_ns", "launch_ns",
                      "after_checkpoint_ns", "overlap_ns")
            return product, b"assembly", dict.fromkeys(values, 1)

        with patch.object(pc.r, "profile", return_value=info), patch.object(pc.r, "headers", headers), \
                patch.object(pc.r, "include_paths", return_value=[]), patch.object(pc.r, "ordinary", ordinary), \
                patch.object(pc.c.pipeline, "replay", replay), patch.object(pc.live, "validate",
                  return_value=dict(skipped=1, retained=1, gaps=2)):
            result = pc.one(parser, root, {}, plugin, prep, source, edited, {"edits":1},
                            True, reverse, overlap=True, frozen=frozen)
        self.assertEqual(checks, [2, 2])
        self.assertIsNone(parser.pending)
        self.assertIsNone(parser.accepted)
        self.assertEqual(result["prep_ns"]+result["replay_ns"]+result["check_ns"], result["total_ns"])
        self.assertGreater(result["input_shared_ns"], 0)
        self.assertEqual(result["control_first"], reverse)

    def test_verified_replays(self):
        for reverse in (False, True):
            with TemporaryDirectory() as path:
                self.simulate(Path(path).resolve(), None, reverse)
                self.assertEqual(self.sent, [True])
                self.assertEqual(self.controls, [int(not reverse)])

    def test_preflight_failure_never_sends(self):
        for problem in ("state", "plan", "source", "header1", "snapshot1"):
            with TemporaryDirectory() as path, self.subTest(problem=problem):
                with self.assertRaises(ValueError):
                    self.simulate(Path(path).resolve(), problem, False)
                self.assertEqual(self.sent, [])
                self.assertEqual(self.controls, [])

    def test_late_failure_is_never_accepted(self):
        for problem in ("poststate", "postplan", "header2", "snapshot2", "control"):
            with TemporaryDirectory() as path, self.subTest(problem=problem):
                with self.assertRaises(ValueError):
                    self.simulate(Path(path).resolve(), problem, False)
                self.assertEqual(self.sent, [True])
