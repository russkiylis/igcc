# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import verify_policy as v


class Driver(unittest.TestCase):
    """An inert compiler and ccache in a path with spaces. No system ccache or GCC required."""
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="edit driver ")
        cls.addClassCleanup(temp.cleanup)
        cls.root = root = Path(temp.name).resolve()
        src = Path(__file__).resolve().parents[3]/"src"
        prefix = root/"prefix"
        (prefix/"bin").mkdir(parents=True)
        fake = root/"ccache"
        for file in (fake, prefix/"bin/gcc", prefix/"bin/g++"):
            file.write_text('#!/bin/sh\nprintf "%s\\n" "$0" "$@"\n')
            file.chmod(0o755)
        code = (src/"igcc.c").read_text()
        # Only change the fixed installation path. Preserve every policy and argument.
        if code.count('"/usr/bin/ccache"') != 2:
            raise ValueError("review the ccache test double")
        (root/"driver.c").write_text(code.replace('"/usr/bin/ccache"', '"'+str(fake)+'"'))
        for label in ("stock", "edit"):
            flags = ["-DIGCC_EDIT_DEFAULT"] if label == "edit" else []
            output = root/label/"ig++"
            output.parent.mkdir()
            subprocess.run([os.environ.get("CC", "cc"), "-std=c17", "-Wall", "-Wextra", "-Werror",
                            "-Wpedantic", "-Wshadow", "-Wformat=2", "-DIGCC_NATIVE", *flags,
                            f'-DIGCC_NATIVE_PREFIX="{prefix}"', "-I", src, root/"driver.c",
                            "-o", output], check=True)
            (output.parent/"igcc").symlink_to("ig++")

    def route(self, label, argv, expected, name="ig++", **opts):
        env = dict(PATH="/usr/bin:/bin", LC_ALL="C", IGCC_TRACE="1",
                   CCACHE_DIR=str(self.root), IGCC_PIPE="0")
        run = subprocess.run([self.root/label/name, *argv], env=env | opts,
                             capture_output=True, text=True, check=True, timeout=15)
        self.assertIn("cache="+expected+" ", run.stderr)
        raw = run.stdout.splitlines()
        if expected != "off":
            self.assertEqual(raw[:2], [str(self.root/"ccache"),
                                       "depend_mode="+("true" if expected == "depend" else "false")])
            raw = raw[2:]
            if expected == "preprocess":
                self.assertEqual(raw[0], "run_second_cpp=true")
                raw = raw[1:]
        self.assertEqual(raw, [str(self.root/"prefix/bin"/("g++" if name == "ig++" else "gcc")), *argv])

    def test_packaged_python(self):
        for script in ("smoke.py", "verify_policy.py"):
            file = Path(__file__).with_name(script)
            compile(file.read_bytes(), str(file), "exec")

    def test_policies(self):
        for name in ("ig++", "igcc"):
            cmd = ["-c", "-MD", "-MF", "out file.d", "-o", "out file.o", "unit.cpp"]
            for label in ("stock", "edit"):
                self.route(label, cmd, "preprocess" if label == "edit" else "depend", name)
                self.route(label, cmd, "preprocess", name, IGCC_CACHE="preprocess", CCACHE_NOCPP2="1")
                for mode, expected in (("auto", "depend"), ("1", "depend"),
                                       ("preprocess", "preprocess"), ("0", "off")):
                    self.route(label, cmd, expected, name, IGCC_CACHE=mode)
                for argv in (["-c", "a.c"], ["-c", "-MMD", "a.c"]):
                    self.route(label, argv, "off", name, IGCC_CACHE="preprocess")
                    self.route(label, argv, "on", name, IGCC_CACHE="1")

    def test_adaptive_strategy(self):
        source, obj = self.root/"changed source.cpp", self.root/"changed object.o"
        source.touch()
        stamp = 1700000000000000000
        def apply(name, ns):
            os.utime(name, ns=(stamp, stamp+ns))
        def check(expected, files=None, mode="adaptive", key="-o"):
            argv = ["-c", "-MD", "-MF", "out file.d", key, str(obj),
                    *(files if files is not None else [str(source)])]
            self.route("edit", argv, expected, IGCC_CACHE=mode)
        check("preprocess")
        obj.touch()
        apply(obj, 12345)
        for ns in (12344, 12345, -10, 12346, 1_000_000_001):
            apply(source, ns)
            check("depend" if ns > 12345 else "preprocess")
        self.route("edit", ["-MD", "-c", str(source), "-o", str(obj)], "depend")
        check("preprocess", [str(source), "other.cc"])
        check("preprocess", [str(source), "-o", str(obj)])
        check("preprocess", ["missing.cc"])
        check("preprocess", key="-MT")
        check("preprocess", mode="preprocess")
        check("depend", mode="auto")
        check("off", mode="0")
        check("off", [str(source), "-MMD"])
        obj.unlink()
        obj.mkdir()
        check("preprocess")

    def test_stock_fallbacks(self):
        for flags in (["-S"], ["-E"], ["-fmodules-ts"], ["-MD", "-MMD"], ["-fsyntax-only"],
                      ["-v"], ["-B", "tool"], ["@args"], ["-include", "file.hpp"],
                      ["-x", "c++-header"], ["-fplugin=x.so"], ["-fprofile-generate"]):
            self.route("edit", ["-c", "-MD", *flags, "a.cpp"], "off")
        for key in ("CCACHE_DISABLE", "CCACHE_PREFIX", "COMPILER_PATH", "DEPENDENCIES_OUTPUT"):
            self.route("edit", ["-c", "-MD", "a.cpp"], "off", **{key:"test"})


class Records(unittest.TestCase):
    def test_exact_misses_and_actions(self):
        modes = set()
        for i in range(6):
            modes.add(v.order(i))
        self.assertEqual(len(modes), 6)
        self.assertEqual(v.order(0), v.order(1)[::-1])
        self.assertFalse(v.edits(["touch", "body"]))
        self.assertFalse(v.edits(["touch", "touch"]))
        row = dict(mode="preprocess", edit="body", edges=1, output="a"*64, wall_ns=9,
                   cpu_ns=10, counters=[0, 0, 1])
        v.step(row, "body", "preprocess")
        for key, value in [("mode", "auto"), ("edit", "touch"), ("edges", 47),
                           ("cpu_ns", True), ("counters", [0,1,0]), ("counters", [0,1,1]),
                           ("output", "wrong")]:
            with self.assertRaises(ValueError):
                v.step(dict(row, **{key:value}), "body", "preprocess")

    def test_controls_and_order(self):
        doc = dict(format=1, compiler=v.FRONTEND, driver="a"*64, settings="b"*64,
                   version="ccache version 4.11.2", jobs=12, pairs=2, edits=["body"],
                   changed={"cold":0, "body":1}, records=[])
        for i in range(2):
            for name in ("cold", "body"):
                for mode in v.order(i):
                    n = v.N if name == "cold" else 1
                    doc["records"].append(dict(mode=mode, edit=name, edges=n, wall_ns=9,
                                               output=("d" if name=="cold" else "e")*64,
                                               cpu_ns=12, counters=[0, 0, n if mode!="off" else 0]))
        v.validate(doc, ["body"], 12, 2)
        for fn in [lambda d: d["records"].pop(), lambda d: d["records"].reverse(),
                   lambda d: d["records"][5].update(output="c"*64),
                   lambda d: d["changed"].update(body=0), lambda d: d.update(jobs=4)]:
            with self.assertRaises(ValueError):
                changed = deepcopy(doc)
                fn(changed)
                v.validate(changed, ["body"], 12, 2)
