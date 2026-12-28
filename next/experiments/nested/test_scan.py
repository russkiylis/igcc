#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import unittest
from opportunities import HERE, find_groups, inspect_file, verify


class Scan(unittest.TestCase):
    def test_contract(self):
        source = b'// banner\n\n#include "a.h"\nint i;\n'
        header = b'// note\n#pragma once\n\n#include "common.h"\nvoid f();\n'
        self.assertEqual(inspect_file("x/a.cpp", source, header),
                         (b'// banner\n\n', header[:header.index(b"void")],
                          source.index(b"int"), b"common.h"))
        for text in (header.replace(b"once", b"twice"), header.replace(b"note", b"note\\"),
                     header.replace(b'"common.h"', b'<common.h>'), b'#define X\n' + header):
            self.assertIsNone(inspect_file("x/a.cpp", source, text))
        for text in (source.replace(b'a.h', b'x.h'), source.replace(b'a.h', b'../a.h'),
                     source.replace(b"banner", b"??/"), b'#ifdef X\n'+source):
            self.assertIsNone(inspect_file("x/a.cpp", text, header))

    def test_group_identity(self):
        entries, contents = [], {}
        for folder, stem, opt in [("a", "x", "-O0"), ("a", "long", "-O0"), ("a", "y", "-O1"),
                                  ("b", "x", "-O0"), ("a", "z", "-O0")]:
            path = f"{folder}/{stem}"
            entries.append((path+".cpp", ("c++", opt)))
            contents[path+".cpp"] = f'#include "{stem}.h"\nint i;\n'.encode()
            leader = b"// other\n" if stem == "z" else b""
            contents[path+".h"] = leader + b'#pragma once\n#include "shared.h"\nint f();\n'
        groups = find_groups(entries, contents.get)
        self.assertEqual(sorted(map(len, groups.values())), [1, 1, 1, 2])

    def test_consistency(self):
        doc = json.loads((HERE/"qtcreator.json").read_text())
        doc["after_two"] += 1
        with self.assertRaisesRegex(ValueError, "counts"):
            verify(doc)


if __name__ == "__main__":
    unittest.main()
