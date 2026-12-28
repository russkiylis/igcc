#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline guards for the release-independent editor experiment."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app import boundary, check_step
from branch import Branch, packet
from invalidate import SCENARIOS, setup, modify, B, TAIL
from source_edits import EDITS, sequence


class Tests(unittest.TestCase):
    def test_offset(self):
        heading = (b'// example\n\n#include "main.h"\n#ifdef WITH_TESTS\n#include <QTest>\n'
                   b'#endif\n\n#include <QLoggingCategory>\n')
        for filename, (help_text, status) in EDITS.items():
            src = heading + b'Q_LOGGING_CATEGORY(test, "example", QtWarningMsg)\n"' + help_text + b'"\n' + status
            cut, changes = sequence(src, filename)
            self.assertEqual(boundary(src), cut)
            self.assertEqual(cut, len(heading))
            self.assertEqual(4, len(changes))
            for body in changes.values():
                self.assertEqual(boundary(body), cut)
        for bad in (heading, b'namespace bad {\n'+src, b'#include HEADER\n'+src):
            with self.assertRaises(ValueError):
                boundary(bad)

    def test_protocol(self):
        self.assertEqual(packet(Path("src/a.cpp"), b"p"), b"p\x05a.cpp")
        for path in ["a.S", "z"*252+".cpp", "bad input.cpp"]:
            with self.assertRaises(ValueError):
                packet(Path(path), b"s")
        with TemporaryDirectory() as tmp:
            first, second = setup(Path(tmp).resolve(), "-O2")
            parent = Branch(first, "no compiler here")
            with self.assertRaises(ValueError):
                parent.edit(first.source)
            with self.assertRaises(ValueError):
                parent.promote(first.source, 1 << 23)
            parent.active = second.source
            with self.assertRaises(ValueError):
                parent.sibling(first.source)
            with self.assertRaises(ValueError):
                parent.edit(first.source)

    def test_change_sets(self):
        for name in SCENARIOS:
            with self.subTest(name=name), TemporaryDirectory() as scratch:
                tmp = Path(scratch).resolve()
                _, second = setup(tmp, "-O0")
                modify(tmp, name)
                self.assertEqual(second.source.read_bytes().startswith(B+TAIL), name != "main-prefix")

    def test_real_change_required(self):
        def doc(a, b, binary, dep="dep"):
            def unit(value):
                return dict(obj=value, count=10, deps=dep)
            return dict(binary=binary, archives=dict(lib=binary), objects={"a":unit(a), "b":unit(b)})

        first = doc("aa", "bb", "first")
        check_step(first, doc("cc", "bb", "second"), "a")
        for bad in (first, doc("aa", "bb", "second"), doc("cc", "dd", "second"),
                    doc("cc", "bb", "first"), doc("cc", "bb", "second", dep="other")):
            with self.assertRaises(ValueError):
                check_step(first, bad, "a")


if __name__ == "__main__":
    unittest.main()
