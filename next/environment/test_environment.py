#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the launcher contract on any host without a real /usr/lib/igcc."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parent


def program(path, source):
    path.write_text("#!/bin/sh\nset -eu\n" + source + "\n")
    path.chmod(0o755)


class Launch(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="igcc kit ")
        self.addCleanup(temp.cleanup)
        self.tree = Path(temp.name)
        self.root = self.tree / "usr/lib/igcc"
        self.tools = self.root / "toolchains/16"
        self.alias = self.root / "bin"
        self.native = self.tools / "bin"
        self.front = self.tools / "libexec/gcc/test-target/16"
        self.bin = self.tree / "usr/bin"
        for path in (self.alias, self.native, self.bin, self.front):
            path.mkdir(parents=True)
        self.kit = self.tree / "igcc-env"
        # Change absolute paths only in this test copy. The distributed
        # launcher does not support a prefix override.
        data = (HERE / self.kit.name).read_text().replace("/usr/lib/igcc", '"'+str(self.root)+'"')
        data = data.replace("/usr/bin/ig", '"' + str(self.bin) + '"/ig')
        self.kit.write_text(data)
        self.kit.chmod(0o755)
        prog = r"""case "$1" in
    -dumpmachine) echo test-target ;;
    -dumpfullversion) echo "${TEST_VERSION-16.2.0}" ;;
    -print-prog-name=cc1*) echo "${TEST_PATH-@FRONT@}/${1#*=}" ;;
    *) exit 54 ;;
esac""".replace("@FRONT@", str(self.front))
        for name in ("cc1", "cc1plus"):
            program(self.front / name, "exit 0")
        for name in ("gcc", "g++", "cc", "c++"):
            program(self.alias / name, prog)
        for name in ("igcc", "ig++"):
            program(self.bin / name, prog)
        for name in ("gcc", "g++", "cpp", "gcc-ar", "gcc-nm", "gcc-ranlib",
                     "gcov", "gcov-dump", "gcov-tool", "lto-dump"):
            program(self.native / name, "exit 0")
        program(self.bin / "igcc-run", 'export RUNTIME=1\nexec "$@"')
        self.env = dict(PATH=os.defpath, CC="old", CXX="old++", LD_LIBRARY_PATH="leave/me")

    def launch(self, *args, expected=0, **env):
        p = subprocess.run([str(self.kit), *args], text=True, capture_output=True,
                           env={**self.env, **env}, timeout=10)
        self.assertEqual(expected, p.returncode, p.stderr)
        return p.stdout

    def test_args_and_environment(self):
        command = "import sys,os,json; print(json.dumps([sys.argv[1:],dict(os.environ)]))"
        args = ["--help", "a b", "", "*", "$HOME", "first\nsecond"]
        for options in ([], ["--"], ["--runtime", "--"]):
            values, env = json.loads(self.launch(*options, sys.executable, "-c", command, *args))
            self.assertEqual(values, args)
            self.assertEqual(env.get("RUNTIME"), "1" if "--runtime" in options else None)
            self.assertEqual(env["LD_LIBRARY_PATH"], "leave/me")
            self.assertEqual(env["PATH"], os.pathsep.join([str(self.alias), str(self.native), os.defpath]))
            self.assertEqual(env["CC"], str(self.alias / "gcc"))
            self.assertEqual(env["CXX"], str(self.alias / "g++"))
            for name in ("CPP", "GCOV", "GCOV_TOOL", "GCOV_DUMP", "LTO_DUMP", "AR", "NM", "RANLIB"):
                tool = name.lower().replace("_", "-")
                if name in ("AR", "NM", "RANLIB"):
                    tool = "gcc-" + tool
                self.assertEqual(env[name], str(self.native / tool))

    def test_exit(self):
        self.launch("sh", "-c", "exit 41", expected=41)
        self.launch("--runtime", "sh", "-c", "exit 42", expected=42)
        self.launch("igcc-no-command-here", expected=127)

    def test_invalid(self):
        for args in ([], [""], ["--"], ["--runtime"], ["--runtime", "--check"],
                     ["--check", "true"], ["--typo"]):
            self.launch(*args, expected=2)
        for version in ("13", "14", "15", "system", "17"):
            self.launch("true", IGCC_GCC=version, expected=2)
        self.launch("true", IGCC_DISABLE="1", expected=2)

    def test_check(self):
        text = self.launch("--check", IGCC_GCC="16", IGCC_DISABLE="0")
        self.assertIn("16.2.0", text)
        for name in ("cc1", "cc1plus"):
            self.assertIn(str(self.front / name), text)
        self.launch("--check", TEST_PATH="/usr/bin", expected=2)
        self.launch("--check", TEST_VERSION="14.2.0", expected=2)
        (self.front / "cc1plus").unlink()
        self.launch("--check", expected=2)

    def test_incomplete_install(self):
        (self.native / "gcc-ar").unlink()
        self.launch("true", expected=2)
        self.assertIn("--check", self.launch("--help"))


if __name__ == "__main__":
    unittest.main()
