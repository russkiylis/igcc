#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from types import SimpleNamespace
from unittest import TestCase
import selective as s


def event(t, fn, uid=None, key=0, flag=0):
    return t, fn, fn+100 if uid is None else uid, s.trace.NA, key, flag


class Selection(TestCase):
    def setUp(self):
        # Reservation under the first function already covered by the prefix.
        # The second new number has no corresponding mark or output.
        self.rows = [
            event(4, 100, flag=1), event(5, 100), event(6, 100),
            event(5, 91), event(6, 91),
            event(11, 72, flag=1), event(13, 72, flag=1), event(5, 72), event(6, 72),
            event(4, 34, key=1, flag=1), event(5, 34), event(6, 34),
            event(5, 58), event(6, 58), event(12, 0),
        ]

    def test_keep_all_users_even_if_not_emitted(self):
        numbers, keep = s.select(self.rows, 5, 1)
        self.assertEqual(numbers, [100, 91, 72, 34, 58])
        self.assertEqual(keep, {3, 4})
        raw = s.generate(numbers, keep)
        self.assertIn(b"current_function_funcdef_no", raw)
        self.assertIn(b"index_ == 5u", raw)
        self.assertIn(b"case 3:", raw)
        self.assertIn(b"case 4:", raw)
        self.assertIn(b"guard partial assembly", raw)
        self.assertIn(b"in_section = nullptr", raw)

    def test_allocation_kind_and_count(self):
        same = s.impact(self.rows, self.rows)
        self.assertTrue(same["same_kind_sequence"])
        self.assertEqual(same["original"], same["replay"])
        self.assertEqual(same["original"], [0, 2, 0, 0, 0, 1, 1, 1, 0])
        variant = self.rows[:-2]+[event(3, 50)]
        self.assertFalse(s.impact(self.rows, variant)["same_kind_sequence"])
        with self.assertRaises(ValueError):
            s.impact(self.rows, self.rows+[event(15, 8)])

    def test_constants_and_exception_labels(self):
        parts = [b"x\n", b"y\n", b"z\n", b".long .LEHB8\n", b".LEHB8:\n.LEHE8:\n"]
        def fixture():
            base = SimpleNamespace(assembly=b"", index=[])
            for part in parts:
                pos = len(base.assembly)
                base.index.append((pos, pos+len(part)))
                base.assembly += part
            return base
        self.assertEqual(s.policy("constants", self.rows, fixture(), 1)[1], {3, 4})
        self.assertEqual(s.policy("constants-eh", self.rows, fixture(), 1)[1], {3, 4, 5})
        parts[4] = b".LC123:\n"
        self.assertEqual(s.policy("constants", self.rows, fixture(), 1)[1], {3, 4, 5})
        parts[4] = b".long .LC123\n"
        rows = self.rows + [event(7, 58)]
        self.assertEqual(s.policy("constants", rows, fixture(), 1)[1], {3, 4, 5})
        with self.assertRaises(ValueError):
            s.policy("other", rows, fixture(), 1)

    def test_inherited_text(self):
        parts = [b".text\n", b"skipped\n", b"\t.type f, @function\n", b"omitted\n",
                 b"\t.align 2\n", b"unused\n", b"\t.text\n.type g, @function\n",
                 b"x\n", b"\t.section .text.test\n.align 2\n"]
        base = SimpleNamespace(assembly=b"", index=[])
        for part in parts:
            pos = len(base.assembly)
            base.index.append((pos, pos+len(part)))
            base.assembly += part
        keep = {3, 5, 7, 9}
        self.assertEqual(s.text_after(base, 1, keep), {2, 4})
        self.assertEqual(s.text_after(base, 2, keep), {4})
        self.assertEqual(s.text_after(base, 1, keep | {4}), {2})
        a, b = base.index[1]
        base.index[1] = (a, b-1)
        self.assertEqual(s.text_after(base, 1, keep), {4})
        code = s.generate(list(range(9)), keep, {2, 4})
        self.assertIn(b"in_section = text_section;", code)
        self.assertIn(b"in_section = nullptr;", code)
        self.assertEqual(s.text_after(base, 1, keep, entry=True), {2, 4})
        code = s.generate(list(range(9)), keep, {2, 4}, entry=True)
        self.assertIn(b"if (skip) in_section = nullptr;", code)
        self.assertEqual(code.count(b"case 3:"), 2)
        self.assertNotIn(b"case 2:", code)
        self.assertIn(b"in_section = text_section;", code)
        for bad in ({3}, {1}, {0}, {8.0}):
            with self.assertRaises(ValueError):
                s.generate(list(range(9)), keep, bad)

    def test_previous_section(self):
        parts = [b"\t.text\n", b".type f,@function\n", b".section .rodata\n", b"\t.align 8\n",
                 b".LC1:\n.text\n", b"f2:\n", b"\t.pushsection .custom\n.popsection\n",
                 b".align 16\n", b".text 2\n", b".align 4\n"]
        base = SimpleNamespace(assembly=b"", index=[])
        for part in parts:
            pos = len(base.assembly)
            base.index.append((pos, pos+len(part)))
            base.assembly += part
        self.assertEqual(s.previous_text(base, {1, 3, 5, 7, 9}), {1, 5})
        self.assertEqual(s.previous_text(base, {3}), set())

    def test_two_edits_can_share_one_reader(self):
        from warm import window
        self.assertEqual(s.select(self.rows, 5, 0)[1], {1, 3, 4})
        keep = {2, 3, 5, 6, 8, 10}
        self.assertEqual(window(1, keep, 1, 11), (3, {5, 6, 8, 10}))
        self.assertEqual(window(1, keep, 4, 11), (6, {8, 10}))
        self.assertEqual(window(6, keep, 3, 11), (6, {8, 10}))
        self.assertEqual(keep, {2, 3, 5, 6, 8, 10})
        for limit in (0, 9, 10, 11):
            with self.assertRaises(ValueError):
                window(1, keep, limit, 11)

    def test_published_warm_totals(self):
        import json
        from pathlib import Path
        data = json.loads(Path(__file__).with_name("warm-amd64.json").read_bytes())
        rows = data["rows"]
        self.assertEqual([(r["edits"],r["control_first"]) for r in rows], [(1,False),(2,True)])
        for row in rows:
            self.assertEqual(row["through"]+row["gaps"], 30706)
            self.assertEqual(row["retained"]+row["skipped"], row["gaps"])
            times = [row[k] for k in ("prep_ns","replay_ns","check_ns")]
            self.assertTrue(all(type(t) is int and t > 0 for t in times))
            self.assertEqual(sum(times), row["total_ns"])
        total = sum(r["total_ns"] for r in rows)
        ordinary = sum(r["direct_ns"] for r in rows)
        self.assertEqual(round((1-total/ordinary)*100, 1), 12.9)
        self.assertEqual(round((total+data["setup_ns"])/1e9, 3), 60.141)

    def test_invalid_boundaries(self):
        for rows in (self.rows[:-2], self.rows[1:] + [event(4, 71, flag=1)],
                     self.rows + [event(1, 34)], self.rows + [event(16, 0)],
                     self.rows + [event(11, 34, uid=1, flag=1)],
                     self.rows + [event(4, 34, flag=0)],
                     self.rows[:-3] + [event(5, 91), event(6, 91)],
                     self.rows[:-3] + [event(5, 58), event(6, 55)]):
            with self.assertRaises(ValueError):
                s.select(rows, 5, 1)
        for through in (-1, 2, 3, 4, 5):
            with self.assertRaises(ValueError):
                s.select(self.rows, 5, through)

    def test_no_arbitrary_plugin_text(self):
        for order, selected in (([0, False], {1}), ([0, "1u"], {1}), ([2, 2], {2}),
                                ([3, s.trace.NA], {2}), ([3, 44], {3}), ([1], {True})):
            with self.assertRaises(ValueError):
                s.generate(order, selected)
