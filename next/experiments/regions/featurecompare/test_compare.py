# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from itertools import permutations
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import ccache_arm as cc
import verify_compare as v


class Trials(unittest.TestCase):
    def setUp(self):
        self.seed = dict(identity="a"*64, control=dict(outputs="b"*64, link_deps=1))
        gcc = dict(stage="gcc", outputs="c"*64, link_deps=1, setup_ns=2, ninja_ns=98,
                   total_ns=100, edges=47, compiled=47, hits=0, rules={}, noop=True, lookup_ns=0)
        ccstep = dict(stage="ccache", outputs=gcc["outputs"], link_deps=1, setup_ns=0, ninja_ns=33,
                      total_ns=33, edges=47, compiled=7, hits=40, counters=[0, 40, 7], noop=True)
        fast = dict(stage="overlap", outputs=gcc["outputs"], link_deps=1, setup_ns=11, ninja_ns=9,
                    total_ns=20, edges=47, compiled=5, hits=42, attempted=True, receipt="d"*64,
                    lookup_ns=5, gate_ns=9, plan_ns=3, image_ns=8, memory_bytes=55, noop=True)
        self.item = dict(name="datestring-token", identity="e"*64, hits=42, changed=3, receipt="d"*64,
                         orders=[v.order(i) for i in range(2)], consumer=v.visits.consumer("datestring-token"),
                         rows=[deepcopy(dict(gcc=gcc, ccache=ccstep, overlap=fast)) for _ in range(2)])

    def test_balanced(self):
        self.assertEqual({tuple(v.order(i)) for i in range(6)}, set(permutations(v.SIDES)))
        v.case(self.item, 2, self.seed)
        self.assertEqual(v.stats(self.item)["speedup"], 5)
        self.assertEqual(v.stats(self.item)["vs_ccache"], 1.65)
        self.assertEqual(cc.delta([2, 2, 49], [2, 42, 56], 47), [0, 40, 7])
        for value in ([1, 44, 55], [2, 42, 55], [3, 42, 56]):
            with self.assertRaises(ValueError):
                cc.delta([2, 2, 49], value, 47)

    def test_bad_measurement(self):
        for side, changes in [
                ("gcc", dict(hits=1)), ("gcc", dict(outputs="8"*64)),
                ("ccache", dict(counters=[0, 39, 7])), ("ccache", dict(counters=[False, 40, 7])),
                ("ccache", dict(noop=False)), ("ccache", dict(setup_ns=1)),
                ("ccache", dict(outputs="2"*64)), ("ccache", dict(link_deps=0)),
                ("ccache", dict(hits=46, counters=[0, 46, 1], compiled=1)),
                ("overlap", dict(receipt="1"*64)), ("overlap", dict(gate_ns=7)),
                ("overlap", dict(total_ns=19)), ("overlap", dict(attempted=False))]:
            with self.subTest(side=side, changes=changes), self.assertRaises(ValueError):
                row = deepcopy(self.item)
                row["rows"][1][side].update(changes)
                v.case(row, 2, self.seed)
        self.item["orders"][1].reverse()
        with self.assertRaises(ValueError):
            v.case(self.item, 2, self.seed)

    def test_independent_controls(self):
        ctrl = self.seed["control"]
        row = dict(self.item["rows"][0]["ccache"], outputs=ctrl["outputs"])
        data = dict(cold=dict(row, hits=0, compiled=47, counters=[0, 0, 47]),
                    warm=dict(row, hits=47, compiled=0, counters=[47, 0, 0]))
        v.controls(data, ctrl)
        for key in data:
            with self.subTest(key=key), self.assertRaises(ValueError):
                v.controls(dict(data, **{key:row}), ctrl)

    def test_layered_cache(self):
        self.item["orders"] = [v.order(i, True) for i in range(2)]
        for trial in self.item["rows"]:
            trial["layered"] = dict(trial["overlap"], stage="layered", counters=[0, 2, 3])
        v.case(self.item, 2, self.seed, True)
        for counters in ([0, 3, 2], [0, 40, 7], [0, 0], [True, 0, 4]):
            with self.subTest(counters=counters), self.assertRaises(ValueError):
                self.item["rows"][0]["layered"]["counters"] = counters
                v.case(self.item, 2, self.seed, True)

    def test_only_safe_miss_calls_ccache(self):
        fallback = cc.Fallback.__new__(cc.Fallback)
        fallback.test = SimpleNamespace(keys={b"x":"src"}, command=lambda s, t:["/g++", "-c", s])
        fallback.env = {}
        for hit in (None, False, ValueError("bad output")):
            with patch.object(cc.ref.Requests, "serve", return_value=hit,
                              side_effect=hit if isinstance(hit, ValueError) else None), \
                    patch.object(cc.subprocess, "run") as launch:
                launch.return_value = SimpleNamespace(returncode=0, stderr=b"", stdout=b"")
                if isinstance(hit, ValueError):
                    with self.assertRaises(ValueError):
                        fallback.serve(b"x")
                else:
                    self.assertIsNone(fallback.serve(b"x"))
                self.assertEqual(launch.call_count, int(hit is False))
                if hit is False:
                    self.assertEqual(launch.call_args.args[0], [cc.CCACHE, "/g++", "-c", "src"])
                    launch.return_value.stderr = b"warning"
                    with self.assertRaises(ValueError):
                        fallback.serve(b"x")

    def test_private_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            seed = root/"seed"
            seed.mkdir(mode=0o700)
            (seed/"ccache.conf").touch()
            (seed/"object").write_bytes(b"example")
            test = SimpleNamespace(tool=SimpleNamespace(env={}))
            pin = cc.snapshot(seed)
            with patch.object(cc, "settings", return_value=("version", "settings")):
                clone = root/"clone"
                env = cc.clone(seed, pin, clone, test, ("version", "settings"))
                self.assertEqual(env["CCACHE_DIR"], str(clone))
                (clone/"object").write_bytes(b"new")
                self.assertEqual(pin, cc.snapshot(seed))
                (seed/"object").write_bytes(b"new")
                with self.assertRaises(ValueError):
                    cc.clone(seed, pin, root/"other", test, ("version", "settings"))
                (seed/"link").symlink_to(clone/"object")
                with self.assertRaises(ValueError):
                    cc.snapshot(seed)

    def test_refuse_extra_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root/"ccache.conf").touch()
            for var in ("CCACHE_SLOPPINESS", "CCACHE_PREFIX", "IGCC_LAB_SESSION"):
                test = SimpleNamespace(tool=SimpleNamespace(env={var:"x"}))
                with self.subTest(var=var), self.assertRaises(ValueError):
                    cc.environment(test, root)
