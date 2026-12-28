#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Guard accounting rules, including partially overlapping Ninja edges and rejected evidence."""
import copy
import json
import unittest

import audit
import edits


class TestLogs(unittest.TestCase):
    def test_overlap_and_multioutput(self):
        log = (b"# ninja log v6\n"
               b"1\t4\t10\tgenerated.cpp\tff1\n"
               b"1\t4\t10\tgenerated.h\tff1\n"
               b"2\t5\t10\ta.cpp.o\tff2\n"
               b"4\t7\t10\tb.cpp.o\tff3\n"
               b"7\t10\t10\tsdk.a\tff4\n"
               b"11\t18\t10\tbin/sdktool\tff5\n")
        self.assertEqual(edits.intervals(log, "sdktool"),
                         dict(edges=dict(compile=2, link=1, archive=1, other=1),
                              ms=dict(gap=2, other=1, overlap=2, compile=3, archive=3, link=7)))

    def test_compaction_preserves_last_per_output(self):
        header = b"# ninja log v6\n"
        a, b = b"1\t3\t4\ta.o\t42\n", b"3\t4\t9\tbin\t51\n"
        later = b"1\t5\t8\ta.o\t42\n"
        update = b"5\t7\t11\tbin\t51\n"
        before = header+a+b+later
        self.assertEqual(edits.recent(before, before+update), update)
        self.assertEqual(edits.recent(before, header+b+later+update).splitlines(), update.splitlines())
        with self.assertRaises(ValueError):
            edits.recent(before, header+b+a+update)

    def test_no_link_or_reversed_clock(self):
        for log in (b"0\t1\t0\tt.cpp.o\ta\n", b"12\t2\t0\tsdktool\tb\n"):
            with self.assertRaises(ValueError):
                edits.intervals(log, "sdktool")

    def test_property_can_require_a_new_header(self):
        name = "Action.qml"
        key = "probe_Action_qml.cpp"
        target = "bin/"+key+".o"
        old = dict(binary="a", probe="a", generated={key: "a"},
                   objects={target: dict(obj="old", deps="first", count=19),
                            "other.cpp.o": dict(obj="fixed", deps="second", count=23)})
        now = copy.deepcopy(old)
        now.update(binary="b", probe="b", generated={key: "b"})
        now["objects"][target].update(obj="new", deps="third", count=27)
        self.assertEqual(edits.product_change(old, now, name), [target])
        now["objects"]["other.cpp.o"]["deps"] = "unrelated"
        with self.assertRaises(ValueError):
            edits.product_change(old, now, name)

    def test_changed_header_rejected(self):
        name = next(iter(edits.EDITS))
        target = "bin/"+name+".o"
        item = dict(binary="x", archives={"a": "f"}, objects={
            target: dict(obj="old", deps="same", count=12)})
        product = copy.deepcopy(item)
        product.update(binary="y", archives={"a": "g"})
        product["objects"][target]["obj"] = "new"
        self.assertEqual(edits.product_change(item, product, name), [target])
        product["objects"][target]["deps"] = "new"
        with self.assertRaises(ValueError):
            edits.product_change(item, product, name)


class TestEvidence(unittest.TestCase):
    def setUp(self):
        self.info = json.loads((audit.RESULTS/"identity.json").read_text())
        self.sdk = json.loads(audit.read("sdktool"))

    def reject(self):
        with self.assertRaises(ValueError):
            audit.clean(self.sdk, self.info, "sdktool", 0, False)

    def test_wrong_compiler(self):
        self.sdk["engine"] = self.sdk["reference"]
        self.reject()

    def test_different_link(self):
        self.sdk["products"]["binary"] = "0"*64
        self.reject()

    def test_wrong_order(self):
        self.sdk["runs"][:2] = self.sdk["runs"][:2][::-1]
        self.reject()

    def test_impossible_clock(self):
        self.sdk["runs"][1]["report"]["steps"][0]["events"][0]["trial_ns"] += 10
        self.reject()

    def test_false_verification(self):
        self.sdk["runs"][1]["report"]["steps"][0]["verified"] = 17
        self.reject()


class TestSessions(unittest.TestCase):
    def setUp(self):
        self.measured = json.loads(audit.read("edits-sdktool"))
        self.control = json.loads(audit.read("verify-sdktool"))
        self.info = json.loads((audit.RESULTS/"identity.json").read_text())

    def test_other_flags(self):
        self.control["options"] = "a"*64
        with self.assertRaises(ValueError):
            audit.paired(self.measured, self.control, True)

    def test_other_edit(self):
        self.control["edits"][-1]["source"] = "b"*64
        with self.assertRaises(ValueError):
            audit.paired(self.measured, self.control, True)

    def test_missing_check(self):
        self.control["runs"][0]["report"]["steps"][1]["verified"] = 0
        with self.assertRaises(ValueError):
            audit.paired(self.measured, self.control, True)

    def test_unrelated_checked_output(self):
        self.control["runs"][0]["report"]["steps"][1]["events"][0]["object"] = "e"*64
        with self.assertRaises(ValueError):
            audit.interactive(self.control, self.info, "sdktool", True)

    def test_missing_relink(self):
        self.control["runs"][0]["steps"][-1]["ninja"]["edges"]["link"] = 2
        with self.assertRaises(ValueError):
            audit.interactive(self.control, self.info, "sdktool", True)

    def test_ignored_edit_time(self):
        self.control["runs"][0]["steps"][2]["ns"] = 5
        with self.assertRaises(ValueError):
            audit.interactive(self.control, self.info, "sdktool", True)


if __name__ == "__main__":
    unittest.main()
