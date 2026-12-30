#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import probe
import reach


def command(sub, stem, flags=("-O2", "-Ione", "-Itwo"), target="Lib", root="lib"):
    src = Path("/src") / root / sub / (stem + ".cpp")
    out = Path("CMakeFiles") / (target + ".dir") / sub / (stem + ".cpp.o")
    return (Path("/build"), "ig++", flags), src, out


class Grouping(unittest.TestCase):
    def setUp(self):
        self.keys = {i: command(sub, stem) for i, (sub, stem) in
                     enumerate((("a", "one"), ("b", "two"), ("b", "three")))}
        self.records = {"guarded": [[i, 0, i] for i in self.keys]}

    def trial(self, labels="GSX", mode="mirrored"):
        return reach.candidates(self.records, self.keys, labels, 3, mode)

    def test_scope(self):
        self.assertEqual(self.trial(), [[0, 1, 2]])
        self.assertEqual(self.trial(mode="merge"), [])
        self.assertEqual(self.trial("GGG", "merge"), [[0, 1, 2]])
        for other in ("L", "Q", "N", "."):
            self.assertEqual(self.trial("GS" + other), [])
        self.keys[0] = command("a/c", "one")
        self.assertEqual(self.trial(mode="siblings"), [])
        self.assertEqual(self.trial(), [[0, 1, 2]])

    def test_mirror(self):
        _, src, out = command("a", "one")
        for bad in (Path("one.cpp.o"), Path("/tmp") / out,
                    Path("CMakeFiles/Lib.dir/b/one.cpp.o"), out.with_name("two.cpp.o"),
                    Path("CMakeFiles/Lib.dir/../one.cpp.o")):
            self.assertIsNone(reach.layout(src, bad))
        self.assertEqual(reach.layout(src, out), (Path("/src/lib"), ("CMakeFiles", "Lib.dir"), ("a",)))

    def test_separation(self):
        for key in (command("a", "one", flags=("-O2", "-Itwo", "-Ione")),
                    command("a", "one", target="Alt"), command("a", "one", root="different"),
                    command("a", "two"), command("b", "one")):
            self.keys[0] = key
            self.assertEqual(self.trial(), [])
        self.keys[0] = command("a", "one")
        for record in ([0, 1, 0], [0, 0, 1]):
            self.records["guarded"][0] = record
            self.assertEqual(self.trial(), [])

    def test_do_not_split_steal_or_repeat(self):
        for labels, trial in (("GGS", [[0, 2]]), ("LLS", [[0, 1, 2]]),
                              ("GGS", [[0, 1], [1, 2]])):
            with self.assertRaises(ValueError):
                reach.replace(dict(groups=[[0, 1]], labels=labels), trial)

    def test_spelling(self):
        self.assertTrue(probe.QT.fullmatch(b"<QtDemo/private/item_p.h>"))
        for token in (b'"QtDemo/a.h"', b"<QtDemo/../a.h>", b"<QtDemo//a.h>",
                      b"<Other/a.h>", b"<QtDemo/a.h> extra"):
            self.assertFalse(probe.QT.fullmatch(token))
        pattern = re.compile(rb"()#include (<[A-Za-z0-9_./+-]+>)\n")
        self.assertTrue(probe.direct(b"#include <x.h>\nx", pattern, bytes))
        for data in (b"#include <x.h>\n", b"#include <a//b>\nx", b"#include <a/../b>\nx",
                     b"#include X\nx", b"#include <x.h> // comment\nx",
                     b"#include <" + b"a"*8192 + b">\nx"):
            self.assertIsNone(probe.direct(data, pattern, bytes))

    def test_interval_model(self):
        self.assertEqual(reach.qt.starts([(0, 2), (1, 3), (2, 4)]), 2)
        self.assertEqual(reach.qt.starts([(0, 5), (1, 4), (2, 3)]), 3)


class Evidence(unittest.TestCase):
    def test_offline_and_pilot(self):
        with patch("subprocess.Popen", side_effect=AssertionError("unexpected process")):
            data = reach.report()
        self.assertEqual(data, json.loads(reach.RESULT.read_bytes()))
        for n, totals in data["summary"].items():
            self.assertEqual((totals["mirrored"]["added"], totals["mirrored"]["intervals"]["reuses"]),
                             {"3": (96, 892), "2": (71, 929)}[n])
        plans = json.loads(reach.qt.RESULT.read_bytes())["plans"]
        rows, times, _ = reach.c.inputs()
        keys = reach.checked(data["records"], plans, rows)
        labels = plans["both-3"]["labels"]
        groups = reach.candidates(data["records"], keys, labels, 3, "siblings")
        pilot = [107, 126, 131, 144, 160, 254, 255, 272, 294]
        self.assertIn(pilot, groups)
        self.assertEqual({labels[i] for i in pilot}, {"S"})
        self.assertEqual(len({keys[i][1].parent for i in pilot}), 6)
        self.assertEqual(reach.qt.occupancy([pilot], rows, times["igcc"])["reuses"], 7)
        for flag in ("-Og", "-std=gnu++17"):
            self.assertIn(flag, keys[pilot[0]][0][2])

    def test_reject_fake_identifiers(self):
        for fake in ([[0, 1, 0]], [[True, 0, 0]], [[-1, 0, 0]]):
            with self.assertRaises(ValueError):
                reach.checked({"direct": fake, "guarded": []}, {}, [])


if __name__ == "__main__":
    unittest.main()
