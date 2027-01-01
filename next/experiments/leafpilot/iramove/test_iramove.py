#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the three move masks, selectors, hash pins and benchmark input format."""
from hashlib import sha256
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main, skipUnless
import json
import lzma
import os

import generate as recipe
import large

ROOT = os.environ.get("PILOT2_GCC_SOURCE") or os.environ.get("GCC16_SOURCE")
# Independently transcribed from the pinned machine description. The four
# columns are unconditional, MMX, SSE, AVX512F matches respectively.
EXPECTED = {
    "DI": (((0, 3), (7,), (), (23, 24, 25)), ((0, 3), (), (), (24,)),
           ((1, 5), (), (16,), (26,))),
    "SI": (((0,), (3,), (), (14, 15, 16)), ((0,), (), (), (15,)), ((1,), (), (), (16,))),
    "QI": (((0, 1, 2, 5, 6), (), (), (9, 10, 11)), ((4,), (), (), (13,)),
           ((8,), (), (), (12,))),
}


class Unit(TestCase):
    def test_unknown(self):
        for bad in ("", "rBz", "r7", "?", "Yx", "#"):
            with self.assertRaises(ValueError):
                recipe.operand(bad, True)
        with self.assertRaises(ValueError):
            recipe.groups("r,r", "m", True, False)

    def test_counters(self):
        marker = b"igcc-iramove-audit 20 17 13 3 1\n"
        self.assertEqual(large.counters(marker + b"diag")[0], b"diag")
        for raw in (b"", marker * 2, marker.replace(b"17", b"16"), marker.replace(b"20", b"10")):
            with self.assertRaises(ValueError):
                large.counters(raw)

    def test_input(self):
        with TemporaryDirectory() as temp:
            d = Path(temp)
            raw = b"int sum(int a, int b) { return a+b; }\n"
            for n, data in (("a.ii", raw), ("a.ii.xz", lzma.compress(raw))):
                path = d / n
                path.write_bytes(data)
                out = d / (n + ".decoded")
                large.prepare(path, out, sha256(raw).hexdigest())
                self.assertEqual(out.read_bytes(), raw)
                with self.assertRaises(FileExistsError):
                    large.prepare(path, out, sha256(raw).hexdigest())
                with self.assertRaises(ValueError):
                    large.prepare(path, d / (n + ".bad"), "0" * 64)

    def test_native_measurements(self):
        root = recipe.HERE / "measurements/x86"
        table = json.loads((root / "large.json").read_text())
        check = json.loads((root / "check.json").read_text())
        self.assertEqual(table["input"], large.SETTINGS)
        self.assertEqual(table["flags"], large.FLAGS)
        self.assertEqual(table["images"]["base"], check["images"]["0"])
        self.assertEqual(check["images"]["0"], check["images"]["1"])
        self.assertEqual(table["products"]["diagnostic_bytes"], 0)
        self.assertEqual(len(check["cases"]), 11)
        self.assertEqual([b["order"] for b in table["blocks"]], ["AB", "BA"])
        for key in ("cpu_ns", "wall_ns"):
            rs = [b["trial"][key] / b["base"][key] for b in table["blocks"]]
            self.assertEqual(table["trial_over_base"][key],
                             dict(median=sum(rs) / 2, AB=rs[0], BA=rs[1], faster=sum(r < 1 for r in rs)))


@skipUnless(ROOT, "set GCC16_SOURCE to the GCC 16.2 tree")
class Pinned(TestCase):
    def test_truth_table(self):
        md = (Path(ROOT) / "gcc/config/i386/i386.md").read_text()
        for name, shapes in EXPECTED.items():
            left, right = recipe.constraints(md, name)
            for (dst, src), expected in zip(((1, 1), (1, 0), (0, 1)), shapes, strict=True):
                groups = recipe.groups(left, right, dst, src)
                for flags in product((False, True), repeat=3):
                    enabled = dict(zip((None, "y", "v", "k"), (True, *flags), strict=True))
                    got = {n for condition, bits in groups.items() if enabled[condition] for n in bits}
                    want = {n for condition, bits in zip(enabled, expected, strict=True)
                            if enabled[condition] for n in bits}
                    self.assertEqual(got, want, (name, dst, src, flags))

    def test_modes(self):
        root = Path(ROOT).resolve()
        for mode in recipe.MODES:
            source = recipe.render(root, mode)
            self.assertEqual("IGCC_TEST_IRAMOVE" in source, mode == "paired")
            self.assertEqual("igcc-iramove-audit" in source, mode == "audit")
            self.assertEqual("return igcc_move_mask;" in source, mode in ("paired", "trial"))
            if mode == "base":
                self.assertEqual(source.split("\n", 1)[1], (root / "gcc/ira.cc").read_text())
            else:
                site = source.index("alternative_mask igcc_move_mask")
                self.assertLess(source.index("  preprocess_constraints (insn);", source.index(recipe.TOP)), site)
                self.assertIn("flag_checking", source[:site])


if __name__ == "__main__":
    main()
