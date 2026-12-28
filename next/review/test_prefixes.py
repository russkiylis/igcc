#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The prefix counts are a static screen, never a compiler cache key."""
import json
import unittest

from prefixes import HERE, headers, group_counts, verify


class Prefixes(unittest.TestCase):
    def test_offsets(self):
        a = b'/* license\n * text */\r\n// more\r\n\r\n # include "a.hpp" // hi\r\n'
        b = b'\n#include <vector>\n'
        text = a + b + b'int i;\n#include "late.hpp"\n'
        self.assertEqual(list(headers(text)), [(b'"a.hpp"', len(a)), (b"<vector>", len(a + b))])

    def test_stops(self):
        for first in (b"// line\\", b"// line??/", b"#if A", b"#define B 1", b"import std;",
                      b"/* not closed", b"#include MACRO", b"#include_next <vector>"):
            with self.subTest(line=first):
                self.assertEqual(list(headers(first + b"\n#include <vector>\n")), [])
        self.assertEqual(list(headers(b"#include <vector>")), [])

    def test_command_directory_and_comments(self):
        def row(name, command, head=b""):
            data = head + b'#include "h"\n' + name.encode()
            return (name, command, list(headers(data)), data)
        rows = [row("a/1", "x"), row("a/2", "x"), row("a/3", "y"), row("b/4", "x"),
                row("a/5", "x", b"// note\n")]
        counts = group_counts(rows, 1)
        self.assertEqual(counts["eligible"], 5)
        self.assertEqual([counts[k]["followers"] for k in ("spelling", "command", "literal")],
                         [4, 3, 1])
        self.assertEqual(counts["literal"]["members"], 2)
        self.assertEqual(group_counts(rows, 2)["eligible"], 0)

    def test_report(self):
        d = json.loads((HERE/"qtcreator-prefixes.json").read_text())
        verify(d)
        d["groups"][0]["literal"]["followers"] += 1
        with self.assertRaises(ValueError):
            verify(d)


if __name__ == "__main__":
    unittest.main()
