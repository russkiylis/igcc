#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline driver tests, with inert substitutes for every GCC driver."""
from pathlib import Path
import os
import subprocess
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]


class Driver(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory(prefix="igcc driver ")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.base = Path(cls.temp.name).resolve()
        cls.prefix = cls.base/"private prefix"
        cls.old = cls.base/"compat"
        cls.old.mkdir()
        native = cls.prefix/"bin"
        native.mkdir(parents=True)
        cls.driver = cls.base/"igcc"
        subprocess.run([os.environ.get("CC", "cc"), "-std=c17", "-Wall", "-Wextra",
                        "-Werror", "-Wpedantic", "-Wshadow", "-Wformat=2", "-DIGCC_NATIVE",
                        f'-DIGCC_NATIVE_PREFIX="{cls.prefix}"', ROOT/"src/igcc.c",
                        "-o", cls.driver], check=True)
        for name in ("gcc", "g++"):
            for exe in [native/name] + [cls.old/f"{name}-{major}" for major in (13, 14, 15)]:
                exe.write_text("#!/bin/sh\nprintf '%s\\n' \"$0\" \"$@\"\n")
                exe.chmod(0o755)

    def invoke(self, name, args, status=0, **kw):
        app = self.base/name
        if not app.exists():
            app.symlink_to(self.driver)
        env = dict(PATH="/usr/bin:/bin", LC_ALL="C", IGCC_CACHE="0", IGCC_COMPAT_BIN=str(self.old))
        result = subprocess.run([app, *args], capture_output=True, text=True, env=env | kw, timeout=10)
        self.assertEqual(result.returncode, status, result.stderr)
        return result

    def test_default_and_compatibility(self):
        args = ["-std=c++98", "source file.cpp", "-std=gnu++26", "-o", "out"]
        for front in ("igcc", "ig++", "gcc", "g++", "cc", "c++"):
            tool = "g++" if front.endswith("++") else "gcc"
            for major in (13, 14, 15, 16):
                exe = self.prefix/"bin"/tool if major == 16 else self.old/f"{tool}-{major}"
                for name, env in ((front, {"IGCC_GCC": str(major)}),
                                  (front+"-"+str(major), {"IGCC_GCC": "13" if major == 16 else "16"})):
                    self.assertEqual(self.invoke(name, args, **env).stdout.splitlines(), [str(exe), *args])
            self.assertEqual(self.invoke(front, args).stdout.splitlines(), [str(self.prefix/"bin"/tool), *args])

    def test_native_arguments(self):
        for args in (["@args file"], ["-B", "/opt/compiler", "-c", "-g", "main.cpp"],
                     ["-flto", "-fuse-ld=mold", "a.o"], ["-fplugin=module.so", "-O2", "-g", "a.c"],
                     ["-fopenmp", "-g", "a.c"], ["-c", "-g", "-no-integrated-cpp", "a.c"],
                     ["-c", "-g", "--no-integrated-cpp", "a.c"], ["-c", "-g", "a.S"],
                     ["-c", "-g", "-save-temps", "a.c"], ["-fmodules-ts", "-g", "-c", "a.cc"],
                     ["--version"], ["-O2", "-o"]):
            result = self.invoke("igcc", args, IGCC_TRACE="1")
            self.assertEqual(result.stdout.splitlines()[1:], args)
            self.assertIn("cache=off", result.stderr)
        self.assertEqual(self.invoke("ig++", ["-g", "-c", "a.cc"]).stdout.splitlines()[1:],
                         ["-pipe", "-g", "-c", "a.cc"])
        self.assertEqual(self.invoke("ig++", ["a.o"], IGCC_LD="bfd").stdout.splitlines()[1:],
                         ["-fuse-ld=bfd", "a.o"])

    def test_invalid(self):
        for bad in ("0", "12", "17", "../13", "16.2", "g++"):
            self.assertIn("IGCC_GCC", self.invoke("ig++", [], 2, IGCC_GCC=bad).stderr)
        self.assertIn("absolute", self.invoke("ig++-13", [], 2, IGCC_COMPAT_BIN="relative").stderr)
        self.assertIn("g++-15", self.invoke("ig++-15", [], 127, IGCC_COMPAT_BIN=str(self.prefix)).stderr)
        if Path("/proc/self/exe").exists():
            loop = self.base/"g++-15"
            if not loop.exists():
                loop.symlink_to(self.driver)
            self.assertIn("itself", self.invoke("ig++-15", [], 126, IGCC_COMPAT_BIN=str(self.base)).stderr)


if __name__ == "__main__":
    unittest.main()
