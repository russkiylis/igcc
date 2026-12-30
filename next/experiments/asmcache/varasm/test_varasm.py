# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline generation, bounded writer and numeric trace validation."""
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parent
GCC = Path(os.environ.get("IGCC_VARASM_SOURCE", HERE.parents[3] / "build/gnu16"))


def local(name):
    spec = spec_from_file_location("varasm_" + name, HERE / (name + ".py"))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


c = local("check")
g = local("generate")
NA = c.NA
ROWS = [
    (10, 1, 50, NA, 0, 0), (3, 1, 50, 77, 0, 12), (7, 1, 50, 77, 1, 0),
    (4, 1, 50, NA, 1, 1), (11, 1, 50, NA, 1, 1), (5, 1, 50, 50, 2, 0),
    (1, 1, 50, 50, 2, 0), (13, 1, 50, NA, 1, 1), (14, 1, 50, 77, 1, 0),
    (8, 1, 50, 77, 12, 0), (19, 1, 50, NA, 2, 0), (9, 1, 50, 77, 64, 0),
    (6, 1, 50, 50, 3, 0), (2, NA, NA, NA, 3, 0), (17, NA, NA, NA, 4, 0),
    (12, NA, NA, NA, 1, 64), (18, NA, NA, NA, 4, 0),
]


def encode(rows):
    footer = (c.END, len(rows), sum(r[0] in c.ALLOC for r in rows), c.checksum(rows), 0, 0)
    return b"".join(c.ROW.pack(*r) for r in [c.HEAD, *rows, footer])


class Generation(unittest.TestCase):
    def test_bad_source(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "gcc").mkdir()
            (root / "gcc/varasm.cc").write_bytes(b"varasm.cc\n")
            for base in (True, False):
                with self.assertRaises(ValueError):
                    g.render(root, base)

    @unittest.skipUnless((GCC / "gcc/varasm.cc").is_file(), "set IGCC_VARASM_SOURCE for original")
    def test_whole_file(self):
        source = (GCC / "gcc/varasm.cc").read_bytes()
        self.assertEqual(g.render(GCC, True), source)
        trace = g.render(GCC)
        self.assertEqual(g.render(GCC), trace)
        self.assertEqual(trace.count(b"IGCC_VA ("), 20)
        self.assertEqual(trace.count(b"const_labelno++;"), 2)
        self.assertEqual(trace.count(b"++const_labelno;"), 2)
        lines = trace.decode().split("\n")
        # Remove just the inserted lines to recover every original byte.
        for n in reversed(sorted(g.SITES)):
            idx = lines.index(f"#line {n}")
            self.assertEqual(lines[idx - 1].strip(), g.SITES[n][1].strip())
            del lines[idx - 1:idx + 1]
        del lines[84:lines.index("#line 85") + 1]
        self.assertEqual("\n".join(lines).encode(), source)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "gcc").mkdir()
            (root / "gcc/varasm.cc").write_bytes(source + b"\n")
            with self.assertRaises(ValueError):
                g.render(root)
            out = root / "exists.cc"
            out.write_bytes(b"sentinel")
            proc = subprocess.run([sys.executable, "-B", HERE / "generate.py", GCC, out], capture_output=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(out.read_bytes(), b"sentinel")


class Reader(unittest.TestCase):
    def test_history_and_first_difference(self):
        self.assertEqual(c.decode(encode(ROWS)), ROWS)
        self.assertEqual(c.summary(ROWS)["labels"], 4)
        self.assertEqual([r[1] for r in c.history(ROWS, 0)],
                         ["tree_new", "tree_request", "tree_mark", "tree_write", "tree_direct"])
        self.assertEqual([r[1] for r in c.history(ROWS, 1)], ["rtl_new", "rtl_hit", "rtl_mark", "rtl_emit"])
        changed = ROWS.copy()
        changed[10] = (*changed[10][:4], 1, 123)
        differences = c.compare(ROWS, c.decode(encode(changed)))
        self.assertEqual(differences["switch"][0][0], 11)
        self.assertIsNone(differences["reserve"])
        self.assertIsNone(differences["emit"])
        self.assertIsNone(c.compare(ROWS, ROWS[:-1])["event"][1])
        with self.assertRaises(ValueError):
            c.history(ROWS, 10)

    def test_corruption(self):
        data = encode(ROWS)
        for bad in (data[:-1], data[:48], data[:-24], data + data, data + bytes(c.LIMIT)):
            with self.assertRaises(ValueError):
                c.decode(bad)
        for i in (0, 32, 61, len(data) - 12, len(data) - 8):
            with self.assertRaises(ValueError):
                c.decode(data[:i] + bytes([data[i] ^ 1]) + data[i+1:])

    def test_rechecks_even_with_new_checksum(self):
        for n, field, value in [(0, 0, 23), (1, 4, 98), (3, 5, 3), (4, 5, 0), (5, 4, 0),
                                (8, 3, 78), (10, 4, 4), (11, 3, 0), (15, 4, 3)]:
            rows = ROWS.copy()
            rows[n] = (*rows[n][:field], value, *rows[n][field+1:])
            with self.subTest(n=n), self.assertRaises(ValueError):
                c.decode(encode(rows))
        for n in (7, 9, 14, 16):
            with self.subTest(remove=n), self.assertRaises(ValueError):
                c.decode(encode(ROWS[:n] + ROWS[n+1:]))

    def test_alias(self):
        rows = ROWS[:13] + [(4, 2, 88, NA, 3, 1), (13, 2, 88, NA, 3, 1), ROWS[14],
                            (16, NA, NA, NA, 3, 1), ROWS[15], (15, NA, NA, NA, 3, 1), ROWS[16]]
        self.assertEqual(c.decode(encode(rows)), rows)
        with self.assertRaises(ValueError):
            c.decode(encode(rows[:-2] + [(15, NA, NA, NA, 3, 0), ROWS[16]]))


@unittest.skipUnless(shutil.which("c++"), "writer test requires a C++ compiler")
class Writer(unittest.TestCase):
    def test_writer(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            src = root / "test.cc"
            src.write_text(r"""
#include <unistd.h>
#include <fcntl.h>
#include <cerrno>
#include <cstdlib>
struct declaration { unsigned uid; };
using tree = declaration *;
#define DECL_UID(d) ((d)->uid)
#define DECL_P(d) true
static declaration fn = {99};
static tree current_function_decl = &fn;
static bool cfun = true;
static int current_function_funcdef_no = 42;
#include "events.inc"
int main (int argc, char **) {
  errno = EDOM;
  igcc_va::start ();
  if (errno != EDOM) return 5;
  int n = argc > 1 ? 262143 : 513;
  for (int i = 0; i < n; ++i)
    IGCC_VA (2, nullptr, i, 0);
  IGCC_VA (17, nullptr, n, 0);
  IGCC_VA (18, nullptr, n, 0);
  return errno == EDOM ? 0 : 6;
}
""")
            exe = root / "writer"
            subprocess.run(["c++", "-std=c++17", "-Wall", "-Werror", "-I", HERE, src, "-o", exe],
                           check=True)
            env = os.environ.copy()
            env.pop("IGCC_VARASM_LOG", None)
            subprocess.run([exe], cwd=root, env=env, check=True)
            log = root / "private"
            env["IGCC_VARASM_LOG"] = str(log)
            subprocess.run([exe], cwd=root, env=env, check=True)
            self.assertEqual(log.stat().st_mode & 0o077, 0)
            self.assertEqual(c.load(log)[512], (2, 42, 99, NA, 512, 0))
            original = log.read_bytes()
            link = root / "link"
            link.symlink_to(log)
            for dest in (str(log), str(link), "relative"):
                env["IGCC_VARASM_LOG"] = dest
                self.assertEqual(subprocess.run([exe], cwd=root, env=env).returncode, 125)
            self.assertEqual(log.read_bytes(), original)
            with self.assertRaises(OSError):
                c.load(link)
            full = root / "full"
            env["IGCC_VARASM_LOG"] = str(full)
            subprocess.run([exe, "overflow"], cwd=root, env=env, check=True)
            self.assertEqual(full.stat().st_size, c.LIMIT)
            with self.assertRaisesRegex(ValueError, "cap"):
                c.load(full)


if __name__ == "__main__":
    unittest.main()
