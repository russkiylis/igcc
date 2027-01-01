#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Host-side tests independent of a GCC source checkout."""
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import shlex
import subprocess
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parent


def module(name):
    spec = spec_from_file_location("pathmiss_" + name, HERE / (name + ".py"))
    result = module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


GEN = module("generate")
CHECK = module("check_paths")
MOCK = r"""
#include <cassert>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#define stat mock_stat
struct stat {};
static int error_number, canonical_calls, probes;
static int stat (const char *, struct stat *)
{
  ++probes;
  errno = error_number;
  return error_number ? -1 : 0;
}
static bool shorter;
static char result[] = "short";
static char *maybe_shorter_path (const char *)
{
  ++canonical_calls;
  if (error_number != ENOENT)
    assert (errno == EINTR);
  return shorter ? result : nullptr;
}
struct mismatch {};
#define abort() throw mismatch{}
#define IGCC_PATHMISS_AUDIT
static bool igcc_pathmiss_enabled;
#include "filter.inc"
#undef abort
int main ()
{
  errno = EINTR;
  igcc_shorter_path ("ignored");
  assert (probes == 0 && canonical_calls == 1);
  igcc_pathmiss_enabled = true;
  const int cases[] = {0, EACCES, ENOTDIR, ELOOP, ENAMETOOLONG, EIO};
  shorter = true;
  for (auto value : cases)
    {
      error_number = value;
      errno = EINTR;
      assert (igcc_shorter_path ("ignored") == result);
    }
  assert (probes == 6 && canonical_calls == 7);
  error_number = ENOENT;
  shorter = false;
  assert (!igcc_shorter_path ("ignored"));
  assert (probes == 7 && canonical_calls == 8);
  shorter = true;
  try { igcc_shorter_path ("ignored"); }
  catch (const mismatch &) { return 0; }
  return 1;
}
"""


class PathTests(unittest.TestCase):
    def test_filter_and_audit(self):
        with TemporaryDirectory() as tmp:
            binary = Path(tmp) / "probe"
            args = [os.environ.get("CXX", "c++"), "-std=c++17", "-Wall", "-Wextra", "-Werror",
                    "-O2", "-I", HERE, "-x", "c++", "-", "-o", binary]
            subprocess.run(args, input=MOCK, text=True, check=True, cwd=tmp)
            subprocess.run([binary], cwd=tmp, check=True, timeout=15)

    def test_abi_guard(self):
        hosts = (("linux", True, ("__linux__=1", "__GLIBC__=2")),
                 ("modern-darwin", True, ("__APPLE__=1", "__DARWIN_UNIX03=1")),
                 ("legacy-darwin", False, ("__APPLE__=1", "__DARWIN_UNIX03=0")),
                 ("unknown-darwin", False, ("__APPLE__=1",)),
                 ("other", False, ()))
        for name, enabled, flags in hosts:
            with self.subTest(host=name):
                args = [os.environ.get("CXX", "c++"), "-x", "c++", "-E", "-P", "-undef",
                        *["-D" + value for value in flags], HERE / "filter.inc"]
                output = subprocess.check_output(args)
                self.assertEqual(b"igcc_path_missing" in output, enabled)
                self.assertIn(b"return maybe_shorter_path (file)", output)

    def test_image_selection(self):
        with self.assertRaisesRegex(ValueError, "need a base"):
            CHECK.check({})
        with self.assertRaisesRegex(ValueError, "need a base"):
            CHECK.check({"lean": HERE / "check_paths.py"})
        with self.assertRaisesRegex(ValueError, "distinct"):
            CHECK.check({"base": HERE / "check_paths.py", "lean": HERE / "check_paths.py"})

    def test_transform(self):
        head = "static char *\nmaybe_shorter_path (const char * file)\n{\n}\n"
        probe = "char * canonical_path = maybe_shorter_path (path);"
        sample = head + probe + "\n"
        for mode in GEN.MODES:
            result = GEN.transform(sample, mode)
            if mode == "base":
                self.assertEqual(result, sample)
                continue
            self.assertEqual(result.count("igcc_shorter_path (path)"), 1)
            self.assertEqual("IGCC_TEST_PATHMISS" in result, mode == "paired")
            self.assertEqual("#define IGCC_PATHMISS_COUNTS" in result, mode == "counts")
            self.assertEqual("#define IGCC_PATHMISS_AUDIT" in result, mode in ("counts", "audit"))
            with self.assertRaises(ValueError):
                GEN.transform(sample + probe, mode)

    def test_markers(self):
        marker = b"igcc-pathmiss-counts 4 2\n"
        self.assertEqual(CHECK.diagnostics(marker + b"note\n", "counts"), (b"note\n", (4, 2)))
        for diag in (marker * 2, b"", b"igcc-pathmiss-counts 1 4\n", b"igcc-pathmiss-counts X 1\n",
                     marker + b"internal compiler error\n"):
            with self.assertRaises(ValueError):
                CHECK.diagnostics(diag, "counts")
        with self.assertRaises(ValueError):
            CHECK.diagnostics(b"igcc-pathmiss-mode=0\n", "paired:1")

    def test_libcpp_order(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            lib = str(out / "libcpp.a")
            objects = ["first.o", "cp/cp-gimplify.o", "last.o"]

            def dry_run(deps, libs):
                return subprocess.run(["make", "-n", "-f", HERE / "trial.mk",
                                       "CXX_OBJS=" + " ".join(objects), "OUT=" + str(out),
                                       "COMPILER=compiler", "LINKER=linker", "LIBDEPS=" + deps,
                                       "LIBS=" + libs, "pathmiss-cxx"],
                                      cwd=out, capture_output=True, text=True)

            good = dry_run(lib, lib)
            self.assertEqual(good.returncode, 0, good.stderr)
            commands = [shlex.split(line) for line in good.stdout.splitlines() if line]
            for name in ("build/genchecksum", "linker"):
                line, = [cmd for cmd in commands if cmd[0] == name]
                pos = line.index("first.o")
                self.assertEqual(line[pos:pos+3], ["first.o", str(out / "cp-gimplify.o"), "last.o"])
                self.assertEqual(line.count(lib), 1)
            for pair in (("libcpp.a", lib), (lib, "libcpp.a")):
                self.assertNotEqual(dry_run(*pair).returncode, 0)


if __name__ == "__main__":
    unittest.main()
