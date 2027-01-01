#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the pinned GCC transformation and a separate model of x86 costs."""
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from unittest import TestCase, main, skipUnless
import json
import os
import shlex
import subprocess

import check as matrix
import generate as recipe
import large

HERE = Path(__file__).resolve().parent
ROOT = os.environ.get("PILOT2_GCC_SOURCE") or os.environ.get("GCC16_SOURCE")


class Unit(TestCase):
    def test_constraints(self):
        self.assertEqual(recipe.operand("=?*rm"), ("MEM", 2))
        self.assertEqual(recipe.operand("*kBk"), ("BK", 0))
        self.assertEqual(recipe.operand("riFo"), ("RM", 0))
        self.assertEqual(recipe.operand("g"), ("RM", 0))
        self.assertEqual(recipe.operand("CBC"), ("NONE", 0))
        for x in ("P", "r7", "Bx", "*", "rBk", "Yx", "*i", "%"):
            with self.assertRaises(ValueError):
                recipe.operand(x)
        with self.assertRaises(ValueError):
            recipe.groups("r,r", "m")

    def test_failed_second_operand(self):
        # Memory on the first operand is observed before a failed second one.
        self.assertEqual(recipe.groups("?m,?*y,*rm", "*y,Bk,*k"), {("MEM", "NONE", 0): 5})

    def test_counters(self):
        raw = b"igcc-costrow-audit 25 18 3 1 7 7\n"
        self.assertEqual(large.counters(raw + b"warning")[0], b"warning")
        for bad in (b"", raw + raw, raw.replace(b"25", b"17"), raw.replace(b"18", b"19")):
            with self.assertRaises(ValueError):
                large.counters(bad)

    def test_reports(self):
        folder = HERE / "measurements"
        source = matrix.moves.SOURCE.read_bytes() + b"\n" + (HERE / "tls.cc").read_bytes()
        for path in (folder / "large.json", folder / "x86/large.json"):
            doc = json.loads(path.read_bytes())
            check = json.loads((path.parent / "check.json").read_bytes())
            self.assertEqual(doc["input"], large.SETTINGS)
            self.assertEqual(doc["flags"], large.FLAGS)
            self.assertEqual(len(check["cases"]), 17)
            self.assertEqual(check["input"], sha256(source).hexdigest())
            self.assertEqual(check["images"]["0"], check["images"]["1"])
            if path.parent.name == "x86":
                self.assertEqual(doc["products"]["diagnostic_bytes"], 0)
                self.assertEqual(doc["products"]["diagnostics"], sha256(b"").hexdigest())
                self.assertEqual(set(check["images"]), {"0", "1"})
            else:
                self.assertEqual(set(check["images"]), {"0", "1", "base", "trial", "audit"})
                self.assertEqual(check["images"]["audit"], doc["images"]["audit"])
            for item, flags in zip(check["cases"], matrix.CASES, strict=True):
                self.assertEqual(item["flags"], list(flags))
                self.assertEqual(item["products"]["diagnostic_bytes"], 0)
                if item["audit"] and ("-fchecking=2" in flags or "-fdump-rtl-ira=cost.dump" in flags):
                    self.assertEqual(item["audit"]["hits"], 0)
            self.assertIn("ira", check["cases"][-1]["products"])
            self.assertEqual(doc["images"]["base"], check["images"]["0"])
            self.assertTrue(doc["switched"])
            self.assertEqual([row["order"] for row in doc["blocks"]], ["AB", "BA"])
            for key in ("wall_ns", "cpu_ns"):
                values = [b["trial"][key] / b["base"][key] for b in doc["blocks"]]
                self.assertEqual(doc["trial_over_base"][key],
                                 dict(AB=values[0], BA=values[1], median=median(values),
                                      faster=sum(r < 1 for r in values)))
            for stats in (check["totals"], doc["audit"]):
                if stats:
                    self.assertEqual(stats["hits"], sum(stats[k] for k in large.FIELDS[2:]))
                    self.assertTrue(0 < stats["hits"] < stats["calls"])


@skipUnless(ROOT, "set GCC16_SOURCE to a GCC 16.2 source tree")
class Pinned(TestCase):
    def test_modes(self):
        root = Path(ROOT).resolve()
        for mode in recipe.MODES:
            text = recipe.render(root, mode)
            self.assertEqual("IGCC_TEST_COSTROW" in text, mode == "paired")
            self.assertEqual("igcc-costrow-audit" in text, mode == "audit")
            self.assertEqual("igcc_apply_cost" in text, mode != "base")
            self.assertNotIn("@TABLES", text)
            if mode == "base":
                self.assertEqual(text.split("\n", 1)[1], (root / "gcc/ira-costs.cc").read_text())
            else:
                self.assertLess(text.index("get_preferred_alternatives (insn)", text.index(recipe.TOP)),
                                text.index("igcc_move_costs (n_alts"))
                self.assertLess(text.index(recipe.LOOP), text.index(recipe.SPILL))
        with self.assertRaises(ValueError):
            recipe.render(root, "unknown")

    def test_pins(self):
        with TemporaryDirectory() as name:
            temp = Path(name)
            for item in recipe.PINS:
                path = temp / "gcc" / item
                path.parent.mkdir(parents=True, exist_ok=True)
                if item == "config/i386/constraints.md":
                    path.write_bytes(b"changed\n")
                else:
                    path.symlink_to((Path(ROOT) / "gcc" / item).resolve())
            with self.assertRaisesRegex(ValueError, "pinned"):
                recipe.render(temp, "trial")

    def test_model(self):
        md = (Path(ROOT) / "gcc/config/i386/i386.md").read_text()
        self.assertEqual(sha256(md.encode()).hexdigest(), recipe.PINS["config/i386/i386.md"])
        with TemporaryDirectory() as folder:
            out = Path(folder)
            strings = ["{" + ", ".join(map(json.dumps, recipe.moves.constraints(md, mode))) + "}"
                       for mode in ("SI", "DI")]
            patterns = "static const char *patterns[][2] = {" + ",".join(strings) + "};\n"
            (out / "generated.inc").write_text(patterns + recipe.helper(md))
            flags = ["-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror"]
            if os.environ.get("PILOT_SANITIZE") == "1":
                flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
            compiler = shlex.split(os.environ.get("CXX", "c++"))
            subprocess.run([*compiler, *flags, "-I", out, HERE / "model.cc", "-o", out / "model"],
                           cwd=out, check=True)
            subprocess.run([out / "model"], cwd=out, check=True, timeout=30)


if __name__ == "__main__":
    main()
