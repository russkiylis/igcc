#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import json
import os
import shlex
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from main import largest, save
from measure import compare_rows
from plan import candidates, flags, read_unit, scan

BANNER = '// Copyright example\n\n'


class Database(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.r = Path(temp.name).resolve()/"project with spaces"
        self.r.mkdir()
        self.db = self.r/"compile_commands.json"

    def cmd(self, name, header=None, extra=()):
        src = self.r/(name+".cpp")
        src.write_text(BANNER+'#include "'+(header or name+".h")+'"\nint f();\n')
        src.with_suffix(".h").write_text(BANNER+'#pragma once\n#include "base.h"\nstruct Thing;\n')
        args = ["/usr/bin/g++", "-std=c++20", "-DSTRING=x y", "-O0", "-fPIC", *extra,
                "-o", "CMakeFiles/t.dir/"+src.name+".o", "-c", str(src)]
        return dict(directory=str(self.r), file=str(src), arguments=args)

    def test_literal(self):
        a = self.cmd("alpha", "../dir.h", ("-MD", "-MT", "old", "-MF", "old.d"))
        a["command"] = shlex.join(a.pop("arguments"))
        b = self.cmd("beta", "../dir.h")
        self.db.write_text(json.dumps([a, b]))
        with patch("subprocess.Popen", side_effect=AssertionError):
            gg, facts = scan(self.db)
        g, = gg
        self.assertEqual((g.mode, len(g.units)), ("literal", 2))
        self.assertEqual(facts["potential_repeats"], 1)
        self.assertEqual(largest(gg, g.key).key, g.key)
        self.assertNotIn("old.d", g.units[0].options)
        self.assertNotIn(str(self.r), json.dumps(facts))
        with self.assertRaises(ValueError):
            largest(gg, "unknown")

    def test_nested(self):
        rows = [self.cmd(k) for k in ("short", "a_longer_stem", "before")]
        a, facts = candidates(rows)
        b, _ = candidates(rows[::-1])
        self.assertEqual(len(a), 1)
        self.assertEqual(a, b)
        self.assertEqual(a[0].mode, "nested")
        self.assertEqual(facts["potential_repeats"], 2)
        self.assertEqual(len({u.cut for u in a[0].units}), 3)
        self.assertEqual(len({u.inner for u in a[0].units}), 1)
        (self.r/"before.h").write_text('#pragma once\n#include "else.h"\nstruct X;\n')
        _, other = candidates(rows)
        self.assertEqual(other["grouped"], 2)
        self.assertEqual(other["ungrouped"], 1)

    def test_disjoint(self):
        rows = [self.cmd("alpha"), self.cmd("beta", "alpha.h"), self.cmd("gamma"), self.cmd("delta")]
        groups, doc = candidates(rows)
        self.assertEqual(doc["grouped"], 3)
        self.assertEqual(doc["potential_repeats"], 2)
        self.assertEqual(len({u.path for g in groups for u in g.units}), 3)
        _, fewer = candidates(rows+rows[:1])
        self.assertEqual(fewer["excluded"]["duplicate source"], 2)
        self.assertEqual(fewer["grouped"], 2)
        rows[-1]["arguments"].insert(1, "-DSPECIAL")
        self.assertFalse(candidates(rows[2:])[0])

    def test_boundaries(self):
        for text in ("// ending \\\n", "// ??/\n", "/*\n*/\n", "#if X\n", "#pragma GCC optimize(\"Ofast\")\n",
                     '#include "file.h" // x\n', '#include <iostream>\n', "\ufeff", "\r\n"):
            row = self.cmd("x")
            p = Path(row["file"])
            p.write_text(text + p.read_text())
            with self.subTest(text=text), self.assertRaises(ValueError):
                read_unit(row)
        (self.r/"x.cpp").unlink()
        (self.r/"x.cpp").symlink_to(self.r/"x.h")
        with self.assertRaises(ValueError):
            read_unit(row)
        self.db.write_text("{}")
        with self.assertRaises(ValueError):
            scan(self.db)

    def test_unsafe(self):
        for unsafe in ("-fplugin=abc", "-fprofile-generate", "-ftime-report", "-g", "-fmodules-ts",
                       "-save-temps", "-gdwarf-5", "@flags", "-include", "-specs=h", "-Bbad", "-Wl,x",
                       "-Wp,-M", "-Wa,-a=out", "-fopt-info=out", "-x", "-o", "-Lpath", "file2.cpp",
                       "-fdiagnostics-file=z", "-MT", "&&", "-DTEST=\n", "-Xassembler", "-flto"):
            row = self.cmd("fixture", extra=(unsafe,))
            with self.subTest(unsafe=unsafe), self.assertRaises(ValueError):
                read_unit(row)
        a = self.cmd("foo")
        a["arguments"][0] = "clang++"
        with self.assertRaises(ValueError):
            read_unit(a)
        for std in ("98", "03", "11", "14", "17", "20", "23", "26", "2a", "2b", "2c"):
            for base in ("c++", "gnu++"):
                f = "-std="+base+std
                self.assertEqual(flags(["g++", f, "-c", "x.cpp"], "x.cpp"), (f,))

    def test_no_execution_and_no_overwrite(self):
        row = self.cmd("file")
        row["command"] = shlex.join(row.pop("arguments"))+" && touch injected"
        self.db.write_text(json.dumps([row]))
        p = subprocess.run([sys.executable, "-I", "-B", Path(__file__).with_name("main.py").absolute(),
                            "scan", self.db], cwd=self.r, capture_output=True)
        self.assertFalse(p.returncode, p.stderr)
        self.assertFalse((self.r/"injected").exists())
        report = self.r/"report"
        save(report, {"a": 1})
        self.assertEqual(stat.S_IMODE(report.stat().st_mode), 0o600)
        with self.assertRaises(FileExistsError):
            save(report, {})
        symlink = self.r/"link"
        symlink.symlink_to(report)
        with self.assertRaises(FileExistsError):
            save(symlink, {})
        self.assertEqual(json.loads(report.read_text()), {"a": 1})

    def test_outputs(self):
        row = dict(status=0, obj="x", size=10, deps="deps", stderr="log")
        for field in row:
            with self.assertRaises(ValueError):
                compare_rows([row], [dict(row, **{field: "other"})], "mock")


if __name__ == "__main__":
    unittest.main()
