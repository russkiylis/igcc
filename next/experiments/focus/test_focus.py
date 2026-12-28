#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import focus


class TestFocus(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root/"build"
        self.folder.mkdir()
        self.src = self.root/"main.cpp"
        self.src.write_text('#include "local.h"\nint main() {}\n')
        out = "CMakeFiles/app.dir/main.cpp.o"
        self.base = dict(file=str(self.src), directory=str(self.folder), output=out,
                         arguments=["/usr/bin/ig++", "-std=c++20", "-O0", "-g0", "-o", out, "-c", str(self.src)])

    def choose(self, row=None):
        return focus.choose([row or self.base], self.folder, self.src)

    def test_full_sequence(self):
        prefix = b'// First\n\n#include "local.h"\n\n# include <QtCore/QDir> // root\n'
        for ending in (b'int main() {}\n', b'\n#define V 2\n', b'#if 0\n#include "other.h"\n#endif\n'):
            self.assertEqual(focus.boundary(prefix+ending), len(prefix))

    def test_do_not_consume_partial_directives(self):
        for data in (b'#include DATA\ncode\n', b'// one\\\n#include "x.h"\ncode\n', b'#include "x.h"\n',
                     b'#include <x>\r\ncode\r\n', b'#if 1\n#include "a.h"\n#endif\ncode\n',
                     b'#include "a.h" /* unfinished\n', b'#include <x>\\\n#define a\n'):
            with self.assertRaises(ValueError, msg=data):
                focus.boundary(data)

    def test_command(self):
        task = self.choose()
        self.assertEqual(task.flags, ("-std=c++20", "-O0", "-g0"))
        self.assertEqual(task.command[-4:], self.base["arguments"][-4:])
        self.assertEqual(task.command[-9:-4], ["-MD", "-MT", task.output, "-MF", task.output+".d"])
        self.assertEqual(task.mode, "single")

    def test_alternate_or_ambiguous(self):
        with self.assertRaises(ValueError):
            focus.choose([self.base, self.base], self.folder, self.src)
        with self.assertRaises(ValueError):
            focus.choose([self.base, dict(self.base, file="other.cpp")], self.folder, self.src)
        for row in (dict(self.base, directory=str(self.root)), dict(self.base, command="unused"),
                    dict(self.base, output="../main.cpp.o")):
            with self.assertRaises(ValueError):
                self.choose(row)

    def test_unsupported_flags(self):
        for flag in ("-gsplit-dwarf", "-flto", "-fsyntax-only", "-save-temps", "@test", "-include",
                     "-gdwarf-2", "-ggdb3", "-gz", "-gcolumn-info"):
            args = [*self.base["arguments"][:-4], flag, *self.base["arguments"][-4:]]
            with self.assertRaises(ValueError, msg=flag):
                self.choose(dict(self.base, arguments=args))

    def test_debug_order(self):
        for sequence in (["-g", "-gdwarf-4"], ["-g3", "-g0"], ["-ggdb"], ["-gdwarf-5", "-g1"]):
            args = [*self.base["arguments"][:-4], *sequence, *self.base["arguments"][-4:]]
            task = self.choose(dict(self.base, arguments=args))
            self.assertEqual(task.flags, tuple(args[1:-4]))
            self.assertEqual(task.command[1:len(task.flags)+1], list(task.flags))
        with self.assertRaises(ValueError):
            self.choose(dict(self.base, arguments=[*args[:-4], "-I", "-g", *args[-4:]]))

    def test_indirect_source(self):
        self.src.rename(self.root/"real.cpp")
        self.src.symlink_to("real.cpp")
        with self.assertRaises(ValueError):
            self.choose()


if __name__ == "__main__":
    unittest.main()
