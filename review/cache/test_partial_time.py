#!/usr/bin/env python3
"""Test the timing boundary, cold paths, output integrity and optional real JSON."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import partial_time as t
from test_once_code import cachelog, stats
from test_once_dwarf import fixture
from test_once_partial import command


REPORTS = {
    "amd64-i3-g0": "b0b44345423b70643f662638199aa05bee16263a1fe6a447d9405bd1c338abdc",
    "amd64-i3-g": "a496d25c6d613b83b4286a820a2ae581921e171881851756076e5e2f3399529f",
    "arm64-g0": "193082640479dd4af312e13b9a04fa75f8ba734024dc2562bb4756e335796b7a",
    "arm64-g": "351efc4b747ffcd3443f3145e12601fdf95e03d3b3ecfef0f2c695b9032dbbad",
}


def log_for(mode):
    if mode == "direct":
        return ""
    log = cachelog(mode == "partial")
    if mode == "depend":
        log = "\n".join(line for line in log.splitlines() if " -E " not in line)
        return log.replace("depend_mode = false", "depend_mode = true")
    if mode == "partial":
        return log.replace(" -E ", " -fdirectives-only -E ").replace(" -c ", " -fdirectives-only -c ")
    return log


class Timing(unittest.TestCase):
    def test_balanced_reverse_pairs(self):
        for n in (4, 6):
            plan = t.order(n)
            self.assertEqual(len(set(map(tuple, plan))), n)
            for first, second in zip(plan[::2], plan[1::2]):
                self.assertCountEqual(first, t.MODES)
                self.assertEqual(first, second[::-1])
            for positions in zip(*plan[:4]):
                self.assertCountEqual(positions, t.MODES)
        with self.assertRaises(ValueError):
            t.order(5)

    def test_reject_mislabeled_cache_settings_and_hits(self):
        for mode in t.MODES:
            counts = stats(mode != "direct")
            t.audit(mode, log_for(mode), counts)
            with self.assertRaises(ValueError):
                t.audit(mode, log_for(mode), counts | {"direct_cache_hit": 1})
            for other in set(t.MODES)-{mode}:
                with self.assertRaises(ValueError):
                    t.audit(mode, log_for(other), counts)

    def test_paired_medians_exclude_group_aggregation_bias(self):
        trials = [{name: dict(wall_ms=p if name == "partial" else b,
                              cpu_ms=2*(p if name == "partial" else b)) for name in t.MODES}
                  for p, b in ((120, 100), (60, 50), (75, 100), (50, 100))]
        wall = t.summarize(trials)["cpp"]["wall_ms"]
        self.assertEqual(wall["median"], 100)
        self.assertEqual(wall["partial_delta"], -7.5)
        self.assertEqual(wall["partial_faster"], 2)
        self.assertAlmostEqual(wall["partial_pct"], -2.5)

    def simulate(self, debug=False, mutate=False, fail=False):
        tmp = tempfile.TemporaryDirectory(dir=t.e.HERE, prefix="test-timing-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root/"qcustomplot.h").touch()
        dest = root/"results"
        calls = []

        def prepare(folder, plot, debug):
            out = folder/"out"
            out.mkdir()
            args = command(folder, t.probe.CHANNEL)+([] if debug else ["-g0"])
            return out, t.e.private_env(folder), args, dict(scripts={}, debug=debug)

        def compile_one(args, cwd, env, capture_output):
            self.assertTrue(capture_output)
            mode, = [m for m, cfg in t.MODES.items()
                     if env["IGCC_CACHE"] == cfg["IGCC_CACHE"] and env.get("CCACHE_NOCPP2") == cfg.get("CCACHE_NOCPP2")]
            self.assertEqual("-fdirectives-only" in args, mode == "partial")
            self.assertEqual("-g0" in args, not debug)
            self.assertEqual("CCACHE_LOGFILE" in env, len(calls) < 4)
            for k in ("CCACHE_DIR", "CCACHE_TEMPDIR"):
                self.assertFalse(any(Path(env[k]).iterdir()))
                (Path(env[k])/"written").touch()
            if "CCACHE_LOGFILE" in env and mode != "direct":
                Path(env["CCACHE_LOGFILE"]).write_text(log_for(mode))
            calls.append(mode)
            obj = cwd/args[args.index("-o")+1]
            self.assertFalse(obj.exists())
            obj.write_bytes(fixture(62, debug and mode == "partial"))
            (cwd/args[args.index("-MF")+1]).write_bytes(b"channel: cache-gain.hpp\n")
            status = 17 if fail and len(calls) == 5 else 0
            return subprocess.CompletedProcess(args, status, b"\xff\n", b" " if mutate and len(calls) == 8 else b"")

        usage = [SimpleNamespace(ru_utime=i*0.25, ru_stime=i*0.125) for i in range(32)]
        with patch.object(t.probe, "prepare", prepare), patch.object(t.subprocess, "run", compile_one), \
             patch.object(t.e, "stats", lambda out, env: stats(env["IGCC_CACHE"] != "0")), \
             patch.object(t.resource, "getrusage", side_effect=usage) as cpu, \
             patch.object(t.time, "perf_counter_ns", side_effect=[i*10**9 for i in range(32)]) as clock, \
             redirect_stdout(StringIO()):
            if fail:
                with self.assertRaisesRegex(ValueError, "compiler exit 17"):
                    t.capture(dest, root, 4, debug)
                self.assertEqual((dest/"failed.stdout").read_bytes(), b"\xff\n")
            else:
                self.assertEqual(t.capture(dest, root, 4, debug), int(mutate))
                self.assertEqual(calls, list(t.MODES)+sum(t.order(4), []))
                self.assertEqual(cpu.call_count, 32)
                self.assertEqual(clock.call_count, 32)
        raw = (dest/"report.json").read_bytes()
        self.assertNotIn(bytes(root), raw)
        return json.loads(raw)

    def test_untimed_controls_and_byte_identity(self):
        for debug in (False, True):
            doc = self.simulate(debug)
            self.assertEqual(doc["status"], "ok")
            self.assertEqual("dwarf" in doc, debug)
            self.assertTrue(all("wall_ms" not in row for row in doc["warmup"].values()))
            for group in doc["trials"]:
                for name, row in group.items():
                    self.assertNotIn("audit", row)
                    self.assertEqual((row["wall_ms"], row["cpu_ms"]), (1000, 375))
                    self.assertEqual(row["hashes"]["stdout"], t.digest(b"\xff\n"))
                    self.assertEqual(row["different"], ["object"] if debug and name == "partial" else [])
                    self.assertFalse(row["unstable"])

    def test_failure_and_untrimmed_stream_difference(self):
        report = self.simulate(mutate=True)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["trials"][0]["depend"]["unstable"], ["stderr"])
        self.assertEqual(self.simulate(fail=True)["status"], "failed")

    def check_recording(self, raw):
        self.assertNotRegex(raw, rb"/(?:home|Users|private|tmp|var/tmp|work|root)/|@|://|(?:\d+\.){3}\d+")
        doc = json.loads(raw)
        self.assertEqual(doc["schema"], "igcc-partial-time-1")
        self.assertEqual(doc["status"], "ok")
        self.assertEqual(doc["errors"], [])
        self.assertEqual(doc["scripts"]["partial_time.py"], t.digest(Path(t.__file__).read_bytes()))
        for name in ("once_partial.py", "once_dwarf.py", "once_code.py", "once_elf.py", "qt.py"):
            self.assertEqual(doc["scripts"][name], t.digest((t.e.HERE/name).read_bytes()))
        self.assertEqual(doc["unit"], t.probe.CHANNEL)
        self.assertEqual(doc["modes"], t.MODES)
        self.assertEqual(doc["partial_extra"], [t.once_partial.DIRECTIVES])
        self.assertEqual(doc["seed"], t.SEED)
        self.assertFalse(doc["pch"])
        self.assertIn("-MD", doc["command"])
        self.assertEqual("-g0" in doc["command"], not doc["debug"])
        self.assertEqual(list(map(list, doc["trials"])), t.order(doc["rounds"]))
        self.assertEqual(doc["summary"], t.summarize(doc["trials"]))
        prefix = {"aarch64": "arm64", "x86_64": "amd64"}[doc["machine"]]
        old = json.loads((t.e.HERE/"data"/("once-partial-"+prefix+".json")).read_bytes())
        self.assertEqual(doc["initial"], old["initial"])
        self.assertEqual(doc["compiler"], old["compiler"])
        self.assertEqual(doc["command"], old["command"]+([] if doc["debug"] else ["-g0"]))
        for name, row in doc["warmup"].items():
            self.assertEqual(row["audit"], t.audit(name, log_for(name), stats(name != "direct")))
            self.assertNotIn("wall_ms", row)
        for trial in doc["trials"]:
            for row in trial.values():
                self.assertNotIn("audit", row)
                self.assertGreater(row["wall_ms"], 0)
                self.assertGreater(row["cpu_ms"], 0)
                self.assertAlmostEqual(row["cpu_ms"], row["user_ms"]+row["system_ms"], places=4)
        for group in [doc["warmup"]]+doc["trials"]:
            for name, row in group.items():
                t.check_counts(name, row["counts"])
                self.assertEqual(row["exit"], 0)
                self.assertEqual(set(row["hashes"]), set(t.FIELDS))
                for value in row["hashes"].values():
                    self.assertRegex(value, r"^[a-f0-9]{64}$")
                self.assertEqual(row["hashes"], doc["warmup"][name]["hashes"])
                self.assertEqual(row["unstable"], [])
                self.assertEqual(row["different"], t.differences(group["direct"]["hashes"], row["hashes"]))
                self.assertEqual(row["different"], ["object"] if name == "partial" and doc["debug"] else [])
                for stream in ("stdout", "stderr"):
                    self.assertEqual(row["hashes"][stream], t.digest(b""))
                if not doc["debug"]:
                    self.assertEqual(row["hashes"]["object"], old["runs"]["g0"]["modes"]["direct"]["object"])
        if doc["debug"]:
            self.assertEqual(doc["dwarf"]["restored_sha256"], doc["warmup"]["direct"]["hashes"]["object"])
            prior = json.loads((t.e.HERE/"data"/("once-dwarf-"+prefix+".json")).read_bytes())
            for key in ("strings", "relocations", "sections", "machine"):
                self.assertEqual(doc["dwarf"][key], prior[key])
        return doc

    def test_recordings(self):
        for label, sha in REPORTS.items():
            with self.subTest(label=label):
                raw = (t.e.HERE/"data"/("partial-time-"+label+".json")).read_bytes()
                self.assertEqual(t.digest(raw), sha)
                info = self.check_recording(raw)
                self.assertEqual(info["machine"], "aarch64" if label.startswith("arm64") else "x86_64")
                self.assertEqual(info["debug"], label.endswith("-g"))
        if "PARTIAL_REPORT" in os.environ:
            self.check_recording(Path(os.environ["PARTIAL_REPORT"]).read_bytes())


if __name__ == "__main__":
    unittest.main()
