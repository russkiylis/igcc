#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline tests for exact CMake command selection and output safety."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from routes import COMPILERS, TOOLCHAIN, WATCHED, Index, candidate, database, enabled, select, signature, split_command
from workers import Slots, output_paths, publish, second_cut


class TestPlan(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.folder = Path(d.name).resolve()
        self.src = self.folder/"source files"
        self.src.mkdir()
        self.rows = []
        for name in ("a", "b", "c"):
            path = self.src/(name+".cpp")
            path.write_text('#include "' + name + '.h"\nint entry;\n')
            path.with_suffix(".h").write_text('#pragma once\n#include "shared.h"\nint item;\n')
            self.rows.append(self.row(path))

    def row(self, path):
        out = "CMakeFiles/work.dir/"+path.name+".o"
        return dict(directory=str(self.folder), file=str(path), output=out,
                    arguments=["/usr/bin/ig++", "-std=gnu++20", "-isystem", "/test path", "-O0", "-g0",
                               "-o", out, "-c", str(path)])

    def test_commands(self):
        selected = select(self.rows, self.folder, {}, 3)
        self.assertEqual(len(selected), 3)
        self.assertEqual({v.mode for v in selected.values()}, {"nested"})
        for key, t in selected.items():
            self.assertEqual(key, signature(self.folder, t.command, {}))
            self.assertEqual(t.command[-9:], ["-MD", "-MT", t.output, "-MF", t.output+".d",
                                              "-o", t.output, "-c", str(t.path)])
            self.assertEqual(t.read()[0], len(b'#include "a.h"\n'))
            self.assertNotEqual(key, signature(self.folder, t.command, {"PATH": ""}))
            self.assertNotEqual(key, signature(self.folder, [*t.command, "-DOTHER"], {}))
            self.assertNotEqual(key, signature(self.src, t.command, {}))
        self.assertEqual(len(WATCHED), len(set(WATCHED)))
        self.assertIn(TOOLCHAIN, COMPILERS)

    def test_flags_and_order(self):
        for row in self.rows:
            row["arguments"][1:1] = ["-DVALUE=1", "-UOLD", "-fstack-clash-protection"]
        self.assertEqual(len(select(self.rows, self.folder, {}, 3)), 3)
        self.rows[0]["arguments"][1:3] = ["-UOLD", "-DVALUE=1"]
        self.assertEqual(select(self.rows, self.folder, {}, 3), {})
        self.assertEqual(len(select(self.rows, self.folder, {})), 2)

    def test_generated(self):
        paths = [self.folder/".rcc/qmlcache"/("module_"+name+"_qml.cpp") for name in ("A", "LongName", "C")]
        rows = [self.row(p) for p in paths]
        group = select(rows, self.folder, {}, 3)
        self.assertEqual(len(group), 3)
        task = next(iter(group.values()))
        self.assertEqual("qml", task.mode)
        with self.assertRaises(OSError):
            task.read()
        task.path.parent.mkdir(parents=True)
        data = b"// /qt/qml/Example/A.qml\n#include <QtQml/qqmlprivate.h>\n"
        task.path.write_bytes(data+b"int a;\n")
        self.assertEqual(len(data), task.read()[0])
        for bad in (b"// extra\n", b"// /bad\\\n", b"/*prefix*/", b"#define X 1\n"):
            task.path.write_bytes(bad+data+b"int a;\n")
            with self.assertRaises(ValueError):
                task.read()

    def test_command_parsing(self):
        import shlex
        from itertools import product
        fragments = ("ab", "ß", " ", "\\", "'", '"', '\t', "\f", "#", "\\ ", "=", "")
        for items in product(fragments, repeat=3):
            text = "cc "+"".join(items)+" -o obj"
            try:
                expected = shlex.split(text)
            except ValueError:
                with self.assertRaises(ValueError):
                    split_command(text)
            else:
                self.assertEqual(split_command(text), expected, text)

    def test_reuse(self):
        p = self.folder/"compile_commands.json"
        p.write_text(json.dumps(self.rows))
        index = Index(self.folder, {}, 2)
        nodes, cached = index.read()
        self.assertFalse(cached)
        self.assertEqual(len(nodes), 3)
        self.assertIs(nodes, index.read()[0])
        self.assertTrue(index.read()[1])
        task = next(iter(nodes.values()))
        task.path.write_text('#include "b.h"\nint another;\n')
        with self.assertRaises(ValueError):
            task.read()
        fresh, cached = index.read(refresh=True)
        self.assertFalse(cached)
        self.assertEqual(len(fresh), 2)
        p.write_text("[]")
        self.assertEqual(index.read(), ({}, False))

    def test_literal(self):
        for row in self.rows:
            Path(row["file"]).write_text('// same\n#include "common.h"\nint x;\n')
        entries = list(select(self.rows, self.folder, {}).values())
        self.assertEqual(len(entries), 3)
        self.assertEqual({v.mode for v in entries}, {"literal"})
        entry = entries[0]
        entry.path.write_text('#include "X.h"\nint x;\n')
        with self.assertRaises(ValueError):
            entry.read()

    def test_db(self):
        path = self.folder/"compile_commands.json"
        rows = self.rows
        import shlex
        for row in rows:
            row["command"] = shlex.join(row.pop("arguments"))
        path.write_text(json.dumps(rows))
        self.assertEqual(len(database(self.folder, {}, 2)), 3)
        path.write_text(json.dumps([*rows, rows[0]]))
        self.assertEqual(len(database(self.folder, {}, 2)), 2)
        path.write_text(json.dumps([*rows, {"output": rows[1]["output"]}]))
        self.assertEqual(len(database(self.folder, {}, 2)), 2)
        real = path.with_suffix(".save")
        path.rename(real)
        path.symlink_to(real)
        with self.assertRaises(ValueError):
            database(self.folder, {}, 2)

    def test_fallback(self):
        for option in ("-g", "-g3", "-flto", "-fplugin=x", "-Wa,-L", "-include-pch", "-include",
                       "-MMD", "-MD", "-MP", "-o", "-Xassembler", "-save-temps", "@file", "-m32",
                       "-Wl,-z,now", "-fmodules-ts", "-fsyntax-only", "-Wp,-MD,a.d", "-fprofile-generate"):
            rows = [dict(r, arguments=r["arguments"][:1]+[option]+r["arguments"][1:]) for r in self.rows]
            self.assertFalse(select(rows, self.folder, {}), option)
        for env in ({"IGCC_CACHE": "1"}, {"IGCC_GCC": "13"}, {"IGCC_GCC": "system"}, {"IGCC_TRACE": "1"},
                    {"CPATH": "x", "GCC_EXEC_PREFIX": "x"}, {"LD_PRELOAD": "x"},
                    {"DEPENDENCIES_OUTPUT": ""}, {"IGCC_EXPERIMENT_CUT": "3"}, {"IGCC_DISABLE": "1"}):
            self.assertFalse(enabled(env))
            self.assertFalse(select(self.rows, self.folder, env))
        for tool in ("ig++", "/usr/bin/g++", "/bin/sh", "/tmp/ig++", "/usr/bin/clang++", "/usr/bin/ccache"):
            rows = [dict(r, arguments=[tool, *r["arguments"][1:]]) for r in self.rows]
            self.assertFalse(select(rows, self.folder, {}), tool)

    def test_no_escape(self):
        for out in ("../a.cpp.o", "/dev/null", "CMakeFiles/app.dir/../a.cpp.o", "a.cpp.o",
                    "CMakeFiles/app.dir/b.cpp.o", "CMakeFiles/app.dir/a.cpp.o\nextra"):
            row = dict(self.rows[0], output=out)
            row["arguments"] = list(row["arguments"])
            row["arguments"][-3] = out
            with self.assertRaises(ValueError):
                candidate(row, self.folder)
        task = next(iter(select(self.rows, self.folder, {}).values()))
        dest = self.folder/task.output
        dest.parent.mkdir(parents=True)
        value = SimpleNamespace(obj=b"object", deps=b"dependencies")
        publish(task, value)
        obj, dep = output_paths(task)
        self.assertEqual(obj.read_bytes(), value.obj)
        self.assertEqual(dep.read_bytes(), value.deps)
        obj.unlink()
        obj.symlink_to(task.path)
        with self.assertRaises(ValueError):
            publish(task, value)
        dep.unlink()
        obj.unlink()
        dest.parent.rmdir()
        dest.parent.symlink_to(self.src)
        with self.assertRaises(ValueError):
            output_paths(task)

    def test_slots(self):
        task = next(iter(select(self.rows, self.folder, {}).values()))
        other = replace(task, flags=("-O3",))
        slots = Slots(self.folder, 2, self.folder)
        with slots.reserve(task) as a:
            a.group = task.group
            with slots.reserve(other) as b:
                self.assertNotEqual(a, b)
                with slots.reserve(other) as full:
                    self.assertIsNone(full)
        with slots.reserve(task) as selected:
            self.assertIs(selected, a)
        slots.close()

    def test_boundary(self):
        start = b'#include "a.h"\n'
        extra = b'\n#ifdef X\n#include "y.hpp"\n#endif\n#include <QtCore/QObject>\n'
        self.assertEqual(second_cut(start+extra+b"int v;\n", len(start)), len(start+extra))
        for tail in (b'#ifdef F\n#include "name.h"\nint a;\n', b'#include "x\\\n.h"\n', b"#define X 3\n",
                     b'#include "x.h"\n', b"#if 1\n#error test\n#endif\n"):
            self.assertEqual(second_cut(start+tail, len(start)), len(start))


if __name__ == "__main__":
    unittest.main()
