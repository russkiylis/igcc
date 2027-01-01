#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import shlex
import subprocess
from tempfile import TemporaryDirectory
import unittest


HERE = Path(__file__).resolve().parent
SPEC = spec_from_file_location("foldreuse", HERE / "generate.py")
candidate = module_from_spec(SPEC)
SPEC.loader.exec_module(candidate)


class FoldReuse(unittest.TestCase):
    def test_rejects_ambiguous_input(self):
        with self.assertRaises(ValueError):
            candidate.change("xx", "x", "y")
        with self.assertRaises(ValueError):
            candidate.rows("typo")
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "gcc/cp").mkdir(parents=True)
            for name in ("cp/cp-gimplify.cc", "cp/tree.cc", "tree.cc"):
                (root / "gcc" / name).write_bytes(b"wrong release")
            with self.assertRaises(ValueError):
                candidate.generate(root, "lean")

    def test_rows(self):
        cxx = shlex.split(os.getenv("CXX", "c++"))
        extra = shlex.split(os.getenv("FOLDREUSE_TEST_FLAGS", ""))
        with TemporaryDirectory() as folder:
            root = Path(folder)
            exe = root / "exercise"
            for mode in candidate.MODES:
                with self.subTest(mode=mode):
                    (root / "candidate.inc").write_text(candidate.rows(mode))
                    subprocess.run([*cxx, "-std=c++11", "-O1", "-Wall", "-Wextra", "-Werror",
                                    *extra, "-UNDEBUG", "-I", root, HERE / "exercise.cc", "-o", exe],
                                   cwd=root, check=True)
                    for active in ("0", "1") if mode == "paired" else ("0",):
                        env = {**os.environ, "IGCC_TEST_FOLDREUSE": active}
                        run = subprocess.run([exe], env=env, cwd=root, capture_output=True,
                                             timeout=90, check=True)
                        self.assertFalse(run.stdout)
                        if mode == "audit":
                            self.assertRegex(run.stderr, rb"^igcc-foldreuse-audit( [0-9]+){11}\n\Z")
                        elif mode == "paired":
                            self.assertEqual(run.stderr, f"igcc-foldreuse-mode={active}\n".encode())
                        else:
                            self.assertFalse(run.stderr)


if __name__ == "__main__":
    unittest.main()
