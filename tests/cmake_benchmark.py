#!/usr/bin/env python3
"""Smoke-test the CMake benchmark on installed Debian tooling. Timings here are not release data."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "bench"))
import report  # noqa: E402


class Comparison(unittest.TestCase):
    def invoke(self, *args, error=None, rounds=1):
        with tempfile.TemporaryDirectory(dir="/var/tmp", prefix="igcc-bench-test-") as tmp:
            output = Path(tmp) / "results" / "probe.json"
            cmd = [sys.executable, ROOT / "bench/cmake_project.py", ROOT / "tests/cmake",
                   output, "--rounds", str(rounds), "-j4", *args]
            # Exercise the package in /usr/bin, even if the caller is working
            # on a separate launcher or uses local CMake and ccache profiles.
            env = dict(PATH="/usr/bin:/bin", LC_ALL="C", HOME=tmp, TMPDIR=tmp,
                       PYTHONDONTWRITEBYTECODE="1")
            p = subprocess.run(cmd, capture_output=True, text=True, env=env)
            if error:
                self.assertNotEqual(p.returncode, 0)
                self.assertIn(error, p.stderr)
                self.assertFalse(output.exists())
                return
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            data = json.loads(output.read_text())
            row, = data["trials"]
            self.assertEqual(row["languages"], ["C", "CXX"])
            self.assertTrue(row["ctest"])
            for mode, times in row["ms"].items():
                self.assertEqual(len(times), rounds)
                self.assertEqual(len(row["cache_stats"][mode]), rounds)
            html = report.render([output])
            self.assertIn("Проект CMake", html)
            self.assertIn(data["machine"], html)
            self.assertIn(data["versions"]["installed_igcc"][0], html)
            return row, html

    def test_default(self):
        row, html = self.invoke("--config", "Release", "--test")
        self.assertEqual(set(row["ms"]), {"GCC", "igcc-compiler", "igcc-empty", "igcc-warm"})
        self.assertNotIn("mold_targets", row)
        self.assertNotIn("Проверено целей ELF", html)

    def test_compare_mold(self):
        row, html = self.invoke("--config", "RelWithDebInfo", "--test", "--compare-mold", rounds=2)
        self.assertEqual(set(row["ms"]), {"GCC", "igcc-compiler", "igcc-empty", "igcc-warm",
                                           "gcc-mold", "igcc-compiler-mold"})
        self.assertEqual(row["order"][0], row["order"][1][::-1])
        self.assertEqual(row["mold_targets"].keys(), row["ms"].keys())
        for mode, outputs in row["mold_targets"].items():
            # The probe has only a few objects, below the threshold for auto mold.
            self.assertEqual(outputs, dict.fromkeys(["bridge", "probe"], mode.endswith("-mold")))
        self.assertIn("Проверено целей ELF в каждой сборке — 2", html)
        row["mold_targets"]["gcc-mold"]["bridge"] = False
        with self.assertRaisesRegex(ValueError, "mold missing"):
            report.trial(row)

    def test_archive_is_not_a_link(self):
        self.invoke("--target", "core", "--compare-mold", error="needs a linked")

    def test_existing_mold(self):
        self.invoke("--compare-mold", "-DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=mold",
                    error="mold already active in the baseline")

    def test_conflicting_option(self):
        self.invoke("--compare-mold", "-DCMAKE_LINKER_TYPE:STRING=MOLD",
                    error="sets CMAKE_LINKER_TYPE")


if __name__ == "__main__":
    unittest.main(verbosity=2)
