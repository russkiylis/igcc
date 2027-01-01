#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Host tests for compact storage, trace validation and private link ordering."""
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import shlex
import subprocess
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parent


def local(name):
    spec = spec_from_file_location("shortwalk_" + name, HERE / (name + ".py"))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GEN = local("generate")
CHECK = local("check_shortwalk")


class TestStorage(unittest.TestCase):
    def exercise(self, audit):
        with TemporaryDirectory() as tmp:
            binary = Path(tmp) / "marks"
            flags = shlex.split(os.environ.get("SHORTWALK_TEST_FLAGS", ""))
            if audit:
                flags.append("-DIGCC_WALK_AUDIT")
            subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-O2",
                            "-Wall", "-Wextra", "-Werror", *flags,
                            str(HERE / "test_marks.cc"), "-o", binary], check=True)
            subprocess.run([binary], check=True, timeout=60)

    def test_local_and_promoted(self):
        self.exercise(False)

    def test_audit_and_injected_failure(self):
        self.exercise(True)


class TestChecks(unittest.TestCase):
    def test_fail_closed(self):
        for raw in (b"", b"128 72 0 0 0 0 0 0 0 0", b"127 72 1 1 0 0 0 0 0 0",
                    b"128 72 1 5 1 1 1 5 0 1", b"128 72 1 5 0 1 0 -1 0 0",
                    b"128 72 1 1 2 0 1 5 0 1", b"128 72 1 1 0 0 1 10 0 2"):
            with self.assertRaises(ValueError):
                CHECK.read_counts(raw)
        row = CHECK.read_counts(b"128 64 1 5 0 1 2 8 1 1")
        self.assertEqual(row["pack_duplicates"], 1)

    def test_markers(self):
        marker = b"igcc-shortwalk-counts 128 64 1 5 0 1 2 8 1 1\n"
        self.assertEqual(CHECK.strip_mark(b"note\n" + marker, CHECK.COUNTS)[0], b"note\n")
        for msg in (b"", marker + marker, marker[:-1], marker.replace(b" 8 ", b" x ")):
            with self.assertRaises(ValueError):
                CHECK.strip_mark(msg, CHECK.COUNTS)

    def test_modes(self):
        self.assertNotIn("IGCC_WALK_AUDIT\n#define", GEN.marks("lean"))
        self.assertIn("#define IGCC_WALK_AUDIT\n", GEN.marks("counts"))
        self.assertIn("#define IGCC_WALK_AUDIT\n", GEN.marks("audit"))
        self.assertNotIn("#define IGCC_WALK_COUNTS", GEN.marks("audit"))
        with self.assertRaises(ValueError):
            GEN.generate(Path("."), "unknown")
        with self.assertRaises(ValueError):
            GEN.change("xx", "x", "y")
        with self.assertRaises(ValueError):
            GEN.change("abc", "z", "y")

    def test_link_order(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            for source in ("cp-gimplify", "pt", "tree", "cp-tree"):
                (out / (source + ".cc")).touch()
            command = ["make", "-n", "-f", str(HERE / "trial.mk"), "igcc-trial",
                       "OUT=" + str(out), "COMPILER=TEST_CXX", "LINKER=TEST_LINK"]
            inputs = "cp/a.o cp/tree.o cp/pt.o cp/b.o cp/cp-gimplify.o"
            backend = "BACKEND=before.a libbackend.a after.a"
            text = subprocess.check_output(command + ["CXX_OBJS=" + inputs, backend], text=True)
            front = f"cp/a.o {out}/cp-tree.o {out}/pt.o cp/b.o {out}/cp-gimplify.o"
            self.assertEqual(text.count(front), 2)
            self.assertEqual(text.count(f"before.a {out}/libbackend.a after.a"), 2)
            self.assertIn(f"llvm-ar-19 p {out}/libbackend.a tree.o", text)
            for value in ("cp/a.o", inputs + " cp/tree.o"):
                fail = subprocess.run(command + ["CXX_OBJS=" + value, backend], capture_output=True)
                self.assertNotEqual(fail.returncode, 0)
            fail = subprocess.run(command + ["CXX_OBJS=" + inputs, "BACKEND=libwrong.a"], capture_output=True)
            self.assertNotEqual(fail.returncode, 0)


if __name__ == "__main__":
    unittest.main()
