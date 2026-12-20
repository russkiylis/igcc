#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the independent accounting checks without a compiler or Qt archive."""
import unittest

import probe


def example():
    lines = [b"one warning\n"]
    for i in range(2):
        for j, code in enumerate(probe.BUCKETS):
            fields = [0] * 8
            if code == "component_ref":
                fields = [2, 1, 0, 1, 0, 0, 1, 0]
            if code == "decl_constant":
                fields = [0, 0, 0, 0, 0, 0, 1, 1]
            if code == "rest":
                fields = [4, 1, 1, 0, 2, 2, 0, 0]
            lines.append(probe.SIGNAL + b"%d %d " % (i, j) +
                         b" ".join(str(n).encode() for n in fields) + b"\n")
    return b"".join(lines)


class TestProbe(unittest.TestCase):
    def setUp(self):
        data, warnings = probe.parse(example())
        self.assertEqual(warnings, b"one warning\n")
        self.rows = data["other"]
        self.previous = dict(probes=6, hits=2, stores=2, changed=2, replaced_hits=1,
                             unhandled={"component_ref": 1})

    def test_identity_hits_and_unstored_results(self):
        probe.compare(self.rows, self.previous)

    def test_replacement_on_skipped_code(self):
        self.rows["component_ref"]["different"] = 1
        self.rows["rest"]["different"] = 0
        with self.assertRaisesRegex(ValueError, "unsafe"):
            probe.compare(self.rows, self.previous)

    def test_declaration_becomes_readable(self):
        self.rows["decl_constant"]["probes"] = 1
        self.rows["rest"]["probes"] -= 1
        with self.assertRaisesRegex(ValueError, "declaration"):
            probe.compare(self.rows, self.previous)

    def test_inconsistent_writes(self):
        self.rows["component_ref"]["identities"] = 0
        with self.assertRaisesRegex(ValueError, "cache activity"):
            probe.compare(self.rows, self.previous)

    def test_total_matches_but_code_differs(self):
        self.previous["unhandled"] = {"expr_stmt": 1}
        with self.assertRaisesRegex(ValueError, "frequency"):
            probe.compare(self.rows, self.previous)

    def test_broken_input(self):
        data = example()
        for bad in (data[:-19], data + data, data.replace(b"v1 0 0", b"v1 1 0"),
                    data.replace(b"v1 1 0 2", b"v1 1 0 -2")):
            with self.assertRaises(ValueError):
                probe.parse(bad)


if __name__ == "__main__":
    unittest.main()
