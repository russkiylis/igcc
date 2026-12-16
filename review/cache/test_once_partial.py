#!/usr/bin/env python3
"""Checks for the separate full/partial preprocessing experiment."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import once_locus
import once_partial as probe
from test_once_code import fixture, cachelog, stats


GXX = shutil.which("g++-14") or shutil.which("g++-16")
DATA = Path(__file__).resolve().parent/"data"
CAPTURES = {
    "amd64": "3f09cea5fd05d6c665e427cf80fac283e0ed9c48ad87e2b497de11bcb43060d2",
    "amd64-i3": "de21031b81eb424444d0ad8919cbceff2b8b2b0a9810d4e654791ed008cb6a45",
    "arm64": "bf0d7821e295ec20f26aacaba92c9c999a105d8bccb383fbeb61bb942059998e",
}


def command(root, output, cxx="ig++"):
    return [cxx, "-DUNIT=7", "-I"+str(root), "-isystem", str(root/"include"),
            "-pipe", "-g", "-std=c++20", "-fPIC", "-MD", "-MT", output,
            "-MF", output+".d", "-o", output, "-c", str(root/"channel00007.cpp")]


class Partial(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=probe.e.HERE, prefix="test-partial-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root/"include").mkdir()

    def test_modes_keep_abi_flags_and_dependency_target(self):
        for extra in ([], ["-g0"]):
            tokens = command(self.root, "channel.o")+extra
            for partial in (True, False):
                first, second = probe.split_command(tokens, "input.ii", partial)
                option = [probe.DIRECTIVES] if partial else []
                self.assertEqual(first[first.index("-MT")+1], "channel.o")
                self.assertEqual(first[first.index("-MF")+1], "channel.o.d")
                self.assertEqual(first[first.index("-o")+1], "input.ii")
                self.assertEqual("-fdirectives-only" in first, partial)
                self.assertIn("-E", first)
                self.assertNotIn("-c", first)
                self.assertEqual(second, ["ig++", "-pipe", "-g", "-std=c++20", "-fPIC",
                                          "-o", "channel.o", "-c", "input.ii"]+extra+option)
            self.assertEqual(tokens, command(self.root, "channel.o")+extra)
        with self.assertRaises(ValueError):
            probe.split_command(command(self.root, "a.o")[:-1], "input.ii", True)

    def test_actual_ccache_flags_required(self):
        base = cachelog(True)
        self.assertEqual(probe.audit(base, stats(), False)["directives_only"], [False, False])
        partial = base.replace(" -c ", " -fdirectives-only -c ").replace(" -E ", " -fdirectives-only -E ")
        self.assertEqual(probe.audit(partial, stats(), True)["directives_only"], [True, True])
        for log in (base, partial.replace(" -fdirectives-only -E ", " -E "), cachelog(False)):
            with self.assertRaises(ValueError):
                probe.audit(log, stats(), True)

    def check_report(self, raw):
        self.assertNotRegex(raw, rb"/(?:home|Users|private|tmp|var/tmp|work|root)/|@|://|(?:\d+\.){3}\d+")
        report = json.loads(raw)
        self.assertEqual(report["schema"], "igcc-once-partial-1")
        self.assertEqual(report["unit"], probe.probe.CHANNEL)
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["scripts"]["once_partial.py"], probe.digest(Path(probe.__file__).read_bytes()))
        self.assertEqual(set(report["runs"]), {"g", "g0"})
        for label, group in report["runs"].items():
            self.assertEqual(group["extra_flags"], ["-g0"] if label == "g0" else [])
            modes = group["modes"]
            self.assertIn(set(modes), (set(probe.MANUAL), set(probe.MANUAL+probe.CACHED)))
            self.assertEqual(modes["full"]["intermediate"]["definitions"], 0)
            self.assertGreater(modes["partial"]["intermediate"]["definitions"], 0)
            self.assertEqual(set(group["comparisons"]), set(modes)-{"direct"})
            for name, delta in group["comparisons"].items():
                if name in probe.CACHED:
                    cache = modes[name]["cache"]
                    self.assertTrue(cache["miss"] and cache["preprocessed_input"])
                    self.assertFalse(cache["run_second_cpp"])
                    self.assertEqual(cache["directives_only"], [name == "cache_partial"]*2)
                fields = ("object", "stripped", "dependencies", "diagnostic")
                self.assertEqual(delta["different"],
                                 [k for k in fields if modes[name][k] != modes["direct"][k]])
                if "object" not in delta["different"]:
                    self.assertEqual(delta["changes"], {})
                    self.assertEqual(delta["changed_unique_functions"], 0)
        return report

    def test_recorded_reports(self):
        if "ONCE_PARTIAL" in os.environ:
            self.check_report(Path(os.environ["ONCE_PARTIAL"]).read_bytes())
        for label, sha in CAPTURES.items():
            with self.subTest(label=label):
                raw = (DATA/("once-partial-"+label+".json")).read_bytes()
                self.assertEqual(probe.digest(raw), sha)
                report = self.check_report(raw)
                old = json.loads((DATA/("once-delta-"+label.split("-")[0]+".json")).read_bytes())
                self.assertEqual(report["machine"], old["machine"])
                self.assertEqual(report["initial"], old["initial"])
                self.assertEqual(report["compiler"]["qcustomplot"], old["qcustomplot"])
                self.assertEqual(report["compiler"]["cc1plus"], old["compiler"])
                self.assertEqual(report["scripts"]["experiment.py"],
                                 json.loads((DATA/"inode-arm64.json").read_bytes())["experiment"])
                for name in ("once_code.py", "once_elf.py", "qt.py", "fixture.py"):
                    folder = DATA.parents[2]/"bench/edit" if name == "fixture.py" else DATA.parent
                    self.assertEqual(report["scripts"][name], probe.digest((folder/name).read_bytes()))
                g0 = report["runs"]["g0"]["modes"]
                self.assertEqual(g0["direct"]["object"], old["inputs"]["g0"]["objects"]["none"])
                self.assertEqual(g0["full"]["object"], old["inputs"]["g0"]["objects"]["once"])
                for debug, run in report["runs"].items():
                    modes = run["modes"]
                    self.assertEqual(set(modes), set(probe.MANUAL+probe.CACHED))
                    self.assertEqual({m["diagnostic"] for m in modes.values()}, {probe.digest(b"")})
                    self.assertEqual(len({m["dependencies"] for m in modes.values()}), 1)
                    for name in ("partial", "full"):
                        for field in ("object", "stripped"):
                            self.assertEqual(modes[name][field], modes["cache_"+name][field])
                        self.assertEqual(run["comparisons"][name], run["comparisons"]["cache_"+name])
                    partial, full = (run["comparisons"][n] for n in ("partial", "full"))
                    self.assertEqual(partial["different"], ["object"] if debug == "g" else [])
                    self.assertEqual(partial["changed_unique_functions"], 0)
                    self.assertEqual(full["different"], ["object", "stripped"])
                    self.assertEqual(full["changed_unique_functions"], 8)
                    self.assertEqual(full["changes"]["exec_payloads"], [7, 7])
                    self.assertEqual(full["exec_bytes"], old["exec_bytes"])
                    self.assertGreater(modes["partial"]["intermediate"]["size"],
                                       modes["full"]["intermediate"]["size"])

    def test_two_amd64_captures(self):
        left, right = [json.loads((DATA/("once-partial-"+name+".json")).read_bytes())
                       for name in ("amd64", "amd64-i3")]
        for field in ("compiler", "initial", "command", "tools", "scripts"):
            self.assertEqual(left[field], right[field])
        for debug in ("g0", "g"):
            for name in probe.MANUAL+probe.CACHED:
                a, b = [report["runs"][debug]["modes"][name] for report in (left, right)]
                self.assertEqual(a["stripped"], b["stripped"])
                self.assertEqual(a["object"] == b["object"], debug == "g0")
                self.assertNotEqual(a["dependencies"], b["dependencies"])

    def test_failed_optional_case_keeps_independent_results(self):
        (self.root/"qcustomplot.h").touch()
        dest = self.root/"report"

        def fake_prepare(tmp, plot, debug):
            self.assertTrue(debug)
            return tmp, {}, command(tmp, "a.o"), dict(scripts={}, debug=True)

        def fake_record(out, target, env, args, mode):
            self.assertEqual("-g0" in args, target.name == "g0")
            if mode == "cache_partial":
                raise ValueError("missing mode")
            raw = fixture(addends=(-8,)) if mode in ("full", "cache_full") else fixture()
            (target/(mode+".o")).write_bytes(raw)
            return dict(object=probe.digest(raw), stripped=probe.digest(raw),
                        diagnostic=probe.digest(b""), dependencies=probe.digest(b"deps"))

        with patch.object(probe.probe, "prepare", fake_prepare), patch.object(probe, "record", fake_record), \
             redirect_stderr(StringIO()), redirect_stdout(StringIO()):
            self.assertEqual(probe.capture(dest, self.root, True), 1)
        report = json.loads((dest/"report.json").read_text())
        self.assertEqual(report["errors"], [["g0", "cache_partial"], ["g", "cache_partial"]])
        for run in report["runs"].values():
            self.assertEqual(run["comparisons"]["partial"]["different"], [])
            self.assertEqual(run["comparisons"]["full"]["different"], ["object", "stripped"])
            self.assertNotIn("cache_partial", run["comparisons"])

    @unittest.skipUnless(GXX, "optional local GCC 14/16 check")
    def test_local_gcc_preprocessor_and_dependency_files(self):
        src = self.root/"channel00007.cpp"
        src.write_text('#include "cache-gain.hpp"\n'+once_locus.SOURCE)
        (self.root/"cache-gain.hpp").write_text("#pragma once\n#define GAIN 7\n")
        env = os.environ | {"HOME": str(self.root), "TMPDIR": str(self.root),
                            "IGCC_DISABLE": "1", "CCACHE_DISABLE": "1"}

        def run(tokens):
            subprocess.run(tokens, env=env, cwd=self.root, check=True, capture_output=True)

        tokens = command(self.root, "channel.o", GXX)+["-g0"]
        obj, dep = self.root/"channel.o", self.root/"channel.o.d"
        run(tokens)
        baseline, dependencies = obj.read_bytes(), dep.read_bytes()
        for partial in (False, True):
            tmp = self.root/"input.ii"
            first, second = probe.split_command(tokens, tmp, partial)
            obj.unlink()
            dep.unlink()
            run(first)
            self.assertEqual(b"\n#define " in tmp.read_bytes(), partial)
            self.assertEqual(dep.read_bytes(), dependencies)
            run(second)
            self.assertEqual(obj.read_bytes() == baseline, partial)


if __name__ == "__main__":
    unittest.main()
