#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the installed source layout without an installed compiler."""
from dataclasses import replace
import importlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch

from stage import stage, VERSION


class Runtime(TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.lib = Path(tmp.name).resolve()/"lib"
        stage(cls.lib)
        sys.path.insert(0, str(cls.lib))
        cls.addClassCleanup(sys.path.remove, str(cls.lib))
        cls.editor = importlib.import_module("editor")
        cls.pipeline = importlib.import_module("pipeline")
        cls.session = importlib.import_module("session")
        for m in (cls.editor, cls.pipeline, cls.session):
            assert Path(m.__file__).parent == cls.lib

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.build = self.root/"build"
        self.build.mkdir()

    def cli(self, *args):
        p = subprocess.run([sys.executable, "-IB", self.lib/"entry.py", *args],
                           text=True, capture_output=True, check=True)
        return p.stdout.strip()

    def test_interface(self):
        self.assertEqual(self.cli("--version"), "igcc-lab "+VERSION)
        self.assertIn("--overlap", self.cli("edit", "--help"))
        self.assertNotIn("--overlap", self.cli("build", "--help"))

    def picks(self, flags, generated=False, kind="literal", env=None):
        path = self.build/"qmlcache" if generated else self.root
        path.mkdir(exist_ok=True)
        rows = []
        for name in ("a", "example", "very_long_name"):
            src = path/(name+("_qml.cpp" if generated else ".cpp"))
            if not generated:
                header = "common.h"
                if kind=="nested":
                    header = src.with_suffix(".h").name
                    src.with_suffix(".h").write_text('#pragma once\n#include "common.h"\nint x;\n')
                src.write_text(f'#include "{header}"\nint n;\n')
            obj = "CMakeFiles/a.dir/"+src.name+".o"
            args = ["/usr/bin/ig++", "-O0", *flags, "-o", obj, "-c", str(src)]
            rows.append(dict(file=str(src), directory=str(self.build), output=obj, arguments=args))
        tasks = self.editor.select(rows, self.build, env or {}, 3)
        for k,t in tasks.items():
            self.assertEqual(k, self.editor.routes.signature(self.build, t.command, env or {}))
        return list(tasks.values())

    def test_debug_options(self):
        for flags in (["-g"], ["-gdwarf-4","-g"], ["-g1"], ["-g2"], ["-ggdb"],
                      ["-g0","-gdwarf-5"], ["-g","-g0"]):
            for mode in ("nested", "literal"):
                tasks = self.picks(flags, kind=mode)
                self.assertEqual([t.mode for t in tasks], [mode]*3)
                self.assertEqual(tasks[0].flags[1:], tuple(flags))
        for options in (["-g3"], ["-g3","-g0"], ["-ggdb","-g3"]):
            self.assertEqual([t.mode for t in self.picks(options)], ["single"]*3)
            self.assertEqual(self.picks(options, True), [])
        for arg in ("-gsplit-dwarf", "-flto", "-fmodules", "-gline-tables-only",
                    "-gdwarf-2", "-gno-record-gcc-switches", "-Wa,-g", "-include-pch"):
            self.assertEqual(self.picks(["-g",arg]), [])
        self.assertEqual(self.picks(["-g"], env={"IGCC_CACHE":"1"}), [])

    def test_after_qml_generation(self):
        tasks = self.picks(["-g"],True)
        self.assertEqual([t.mode for t in tasks], ["qml"]*3)
        for i,t in enumerate(tasks):
            self.assertFalse(t.path.exists())
            t.path.write_text("// /Qt/Test"+str(i)+".qml\n#include <QtQml/qqmlprivate.h>\nint n;\n")
            self.assertGreater(t.read()[0], 0)
            t.path.write_text("// /Qt/Test.qml\n#include <vector>\nint n;\n")
            with self.assertRaises(ValueError):
                t.read()

    def pool(self, count, overlap):
        folder = self.root/str(len(list(self.root.iterdir())))
        folder.mkdir()
        pool = self.editor.Slots(folder, count, self.lib, overlap=overlap)
        self.addCleanup(pool.close)
        pool.begin()
        pool.begin()
        return pool

    def test_busy_lane(self):
        a,b,_ = self.picks(["-g3"])
        for count,enabled in ((1,True),(2,False),(2,True)):
            pool = self.pool(count,enabled)
            with pool.reserve(a) as first:
                self.assertEqual(first.overlap, count==2 and enabled)
                if count==2:
                    with pool.reserve(b) as second:
                        self.assertFalse(second.overlap)
            pool.begin()
            with pool.reserve(b) as late:
                self.assertEqual(late.overlap, count==2 and enabled)

    def test_never_truncate_a_sibling(self):
        single = self.picks(["-g3"])[0]
        nested = self.picks(["-g"],kind="nested")[1]
        s = SimpleNamespace(active=None, editor_offset=None, asm_offset=7,
                            job=SimpleNamespace(source=single.path))
        self.assertEqual(self.pipeline.boundary(s,single),7)
        for wrong in (nested, replace(single, path=nested.path), replace(single, mode="literal")):
            with self.assertRaises(ValueError):
                self.pipeline.boundary(s,wrong)
        s.active=nested.path
        with self.assertRaises(ValueError):
            self.pipeline.boundary(s,nested)
        s.editor_offset=29
        self.assertEqual(self.pipeline.boundary(s,nested),29)
        with self.assertRaises(ValueError):
            self.pipeline.boundary(s,single)

    def test_private_diagnostics(self):
        for msg,reason in ((b"private name: error", "diagnostic"),
                           (b"igcc-resume: time-dependent macro", "time macro"),
                           (b"igcc-resume: include search changed", "changed search")):
            event={}
            v=SimpleNamespace(status=125 if msg.startswith(b"igcc") else 1,diagnostics=msg)
            self.assertEqual(self.editor.failure(v,event),reason)
            self.assertNotIn(msg.decode(),json.dumps(event))
            self.assertEqual(event["diagnostic_bytes"],len(msg))
            self.assertEqual(len(event["diagnostic_sha256"]),64)

    def test_fallback_closes_parent(self):
        pool=self.pool(2,True)
        task=self.picks(["-g3"])[0]
        with pool.reserve(task) as lane:
            for err in (OSError(),TimeoutError(),RuntimeError(),ValueError("igcc-resume: bad state")):
                with patch.object(lane,"perform",side_effect=err), patch.object(lane,"close") as close:
                    self.assertNotEqual(lane.compile(task,False,True,{}),"shared")
                    close.assert_called_once_with(force=True)


if __name__=="__main__":
    main()
