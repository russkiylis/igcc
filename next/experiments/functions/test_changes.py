#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise block matching and reject misleading deltas without a compiler."""
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import unittest

from compare import asm_blocks, delta, digest, gimple_blocks
from verify_changes import recorded, verify


class Blocks(unittest.TestCase):
    def test_asm(self):
        f = b"\t.type\t_Z1fv, @function\n_Z1fv:\njmp .L1\n.L1:\n\t.size\t_Z1fv, .-_Z1fv\n"
        g = f.replace(b"_Z1fv", b"_Z1gv")
        outside = b"\t.file\t\"test.cc\"\n\t.section\t.rodata\n"
        stream = outside + f + g + b"\t.text\n"
        both, m = asm_blocks(BytesIO(stream))
        self.assertEqual(both, {b"_Z1fv": (len(f), digest(f)), b"_Z1gv": (len(g), digest(g))})
        self.assertEqual(m["outside"], digest(outside+b"\t.text\n"))
        self.assertEqual(m["assembly"], digest(stream))
        self.assertEqual(m["bytes"], len(stream))
        changed, _ = asm_blocks(BytesIO(f.replace(b".L1", b".L2")+g))
        self.assertEqual(delta(both, changed)["different"], 1)
        reverse, _ = asm_blocks(BytesIO(g+f))
        self.assertIs(delta(both, reverse)["same_order"], False)
        for bad in [f+f, f[:32], f.replace(b"size\t_Z1f", b"size\t_Z1g"), f[:32]+g, outside]:
            with self.assertRaises(ValueError):
                asm_blocks(BytesIO(bad))

    def test_dump(self):
        one = b";; Function f<int> (int) (_Z1fIiEvi, funcdef_no=1024, decl_uid=124)\n{\nreturn;\n}\n"
        two = one.replace(b"_Z1f", b"_Z1g")
        old = gimple_blocks(BytesIO(b"\n"+one+two))
        new = gimple_blocks(BytesIO(one.replace(b"1024", b"1025")+two))
        self.assertEqual(new[b"_Z1gIiEvi"], (len(two), digest(two)))
        self.assertEqual(delta(old, new)["different"], 1)
        self.assertEqual(delta(old, gimple_blocks(BytesIO(two)))["removed"], 1)
        self.assertEqual(delta(gimple_blocks(BytesIO(two)), old)["inserted"], 1)
        for bad in [b"x\n", one+one, b";; Function x\n", b"ignored\n"+two]:
            with self.assertRaises(ValueError):
                gimple_blocks(BytesIO(bad))

    def test_reject_false_reports(self):
        for path, value in [
            ("tool cc1plus", "0"*64), ("changes branch compare ir1_asm0", 0),
            ("changes string compare outside_unchanged", True), ("base split status", 1),
            ("changes loop after source", recorded()["base"]["source"]),
            ("changes value compare asm total_bytes", 1), ("changes string after direct_ns", 0),
            ("changes branch compare ir same_order", False), ("changes string after gimple_count", 5),
        ]:
            doc = recorded()
            cursor = doc
            *keys, field = path.split()
            for key in keys:
                cursor = cursor[key]
            cursor[field] = value
            with self.subTest(path=path), redirect_stdout(StringIO()), self.assertRaises(ValueError):
                verify(doc)


if __name__ == "__main__":
    unittest.main()
