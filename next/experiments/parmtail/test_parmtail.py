#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline evidence checks. Set GCC16_SOURCE to also verify clean patch replay."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from compare import NAMES, TOTAL, cc, declarations
from diagnostics import probes
from generate import END, PIN, UNIT, patch_text, render
from inspect_vectors import RECOVERY
from paired import schedule, verify as verify_blocks
from paired_source import render_pair
from vectors import traced
from verify import verify

ROOT = Path(__file__).resolve().parent
LAB_PIN = "9c1e30c104fcf75db717afc320465c48531854d26c660eb861feb2deb2f2d528"
LAB_PATCHED = "e697eccb0cba002cda03ecc42134314c529546373800c738b8285f69763dbad8"
LAB_SOURCE = ROOT.parents[2]/"compiler/lab5"/UNIT
PATCHED = "5354fff723c3e11a168a6f1149d114837e5e1ea1492fe0c44c2ad445525697f6"


def saved(name):
    return json.loads((ROOT/"results"/("mac-" + name + ".json")).read_bytes())


class TestCursor(unittest.TestCase):
    def test_pristine_only(self):
        for fn in (render, traced):
            for baseline in (True, False):
                with self.assertRaises(ValueError):
                    fn(b"GCC 16.2", baseline)

    @unittest.skipUnless(os.environ.get("GCC16_SOURCE"), "requires a local GCC 16.2 tree")
    def test_patch_and_locations(self):
        source = Path(os.environ["GCC16_SOURCE"])/UNIT
        data = source.read_bytes()
        self.assertEqual(sha256(data).hexdigest(), PIN)
        self.assertEqual(render(data, True), data.decode())
        trial = render(data)
        self.assertEqual(sha256(trial.encode()).hexdigest(), PATCHED)
        patch = patch_text(data, trial)
        self.assertEqual((ROOT/"parmtail.patch").read_text(), patch)
        self.assertNotIn("\n \n", patch)
        self.assertIn("@@ -20548,6 +20548,7 @@", patch)
        emitted = render(data, filename=source)
        self.assertTrue(emitted.startswith(f'#line 1 "{source}"\n'))
        end = data.decode().index(END, data.decode().index("cp_parser_template_parameter_list (cp_parser* parser)\n{"))
        self.assertIn("#line %d\n" % (data.decode()[:end].count("\n")+1) + END, emitted)
        self.assertNotIn("parmtail-vector", trial)
        self.assertEqual(traced(data).count("parmtail-vector"), 1)
        pair = render_pair(data, source)
        self.assertEqual(pair.count('getenv ("IGCC_TEST_PARMTAIL")'), 1)
        self.assertEqual(pair.count("igcc_head_list (cp_parser* parser)"), 1)
        self.assertEqual(pair.count("igcc_tail_list (cp_parser* parser)"), 1)
        self.assertNotIn("IGCC_TEST_PARMTAIL", trial)
        patch = (ROOT/"parmtail.patch").read_bytes()
        with TemporaryDirectory() as work:
            target = Path(work)/UNIT
            target.parent.mkdir(parents=True)
            target.write_bytes(data)
            for args, expected in (([],trial.encode()), (["-R"],data)):
                subprocess.run(["patch","-t","-F","0","-p1",*args], input=patch, cwd=work, check=True)
                self.assertEqual(target.read_bytes(), expected)

    @unittest.skipUnless(LAB_SOURCE.is_file(), "requires the staged Lab6 parser")
    def test_lab6(self):
        data = LAB_SOURCE.read_bytes()
        self.assertEqual(sha256(data).hexdigest(), LAB_PIN)
        with self.assertRaises(ValueError):
            render(data)
        self.assertEqual(data.decode().split("cp_parser_template_parameter_list (cp_parser* parser)\n{")[0].count("\n")+1,20868)
        with TemporaryDirectory() as folder:
            out = Path(folder)/UNIT
            out.parent.mkdir(parents=True)
            out.write_bytes(data)
            patch = (ROOT/"parmtail.patch").read_bytes()
            for args, expected in (([],LAB_PATCHED), (["-R"],LAB_PIN)):
                subprocess.run(["patch","-t","-F","0","-p1",*args], input=patch, cwd=folder, check=True)
                self.assertEqual(sha256(out.read_bytes()).hexdigest(), expected)

    def test_width(self):
        for width in NAMES.values():
            text = declarations(width)
            self.assertEqual(text.count("class T"),TOTAL)
            self.assertEqual(len(text.splitlines()), TOTAL//width)

    def test_pairing(self):
        first, repeat = saved("six"), saved("reverse")
        self.assertEqual(set(verify(first)), set(NAMES) | set(cc.QT))
        self.assertEqual(list(verify(repeat, first)), list(reversed(NAMES)))
        self.assertEqual(first["images"], repeat["images"])
        self.assertEqual(list(first["images"].values()), saved("corpus")["images"])
        for key, val in [("rounds",5), ("images", {"base":"a"*64,"tail":"a"*64})]:
            with self.assertRaises(ValueError):
                verify({**first, key:val})
        repeat["cases"]["n1"]["rows"][1] = repeat["cases"]["n1"]["rows"][0]
        with self.assertRaisesRegex(ValueError, "order"):
            verify(repeat)
        first["diagnostics"]["missing_type"]["products"][0] = 0
        with self.assertRaisesRegex(ValueError, "status"):
            verify(first)

    def test_fixed_sources(self):
        fixed, aa = saved("fixed"), saved("control")
        self.assertEqual(set(verify(fixed, saved("six"))),set(cc.QT))
        self.assertEqual(aa["kind"], "A/A")
        self.assertEqual(aa["sha256"], fixed["images"]["base"])
        self.assertEqual(set(aa["cases"]), set(cc.QT))
        for name, case in aa["cases"].items():
            self.assertEqual(case["input"], fixed["cases"][name]["input"])
            self.assertEqual(len(case["rows"]), aa["rounds"])
            for n, row in enumerate(case["rows"]):
                self.assertEqual(list(row), ["original", "rebuild"][::1 if n%2==0 else -1])
                self.assertTrue(all(type(x) is int and x>0 for pair in row.values() for x in pair))

    def test_balanced_blocks(self):
        names = list(cc.QT)
        plan = list(schedule(names, 12, 162053))
        self.assertEqual(plan, list(schedule(names,12,162053)))
        self.assertNotEqual(plan, list(schedule(names,12,162054)))
        self.assertEqual(len(plan), 18)
        for i in range(6):
            self.assertEqual(sorted(name for b,name,_ in plan if b==i), sorted(names))
        for _,_,order in plan:
            self.assertIn(order, ((1,0,0,1),(0,1,1,0)))
        with self.assertRaises(ValueError):
            list(schedule(["n1","n1"], 2, 1))

    def test_one_binary(self):
        data = saved("paired")
        self.assertFalse(data["negative"])
        self.assertEqual(set(verify_blocks(data)), set(data["inputs"]) | {"qt"})
        original = saved("six")
        for key,h in data["inputs"].items():
            self.assertEqual(h, original["cases"][key]["input"])
        data["blocks"][0]["order"] = [0,0,0,0]
        with self.assertRaisesRegex(ValueError, "order"):
            verify_blocks(data)

    def test_recovery(self):
        vectors = saved("vectors")
        self.assertEqual(set(vectors["checks"]), {k for k,*_ in probes()})
        self.assertEqual(set(vectors["recovery"]), set(RECOVERY))
        for key, (_, expected) in RECOVERY.items():
            self.assertEqual(vectors["recovery"][key], [expected.split(),["U@0","N@1"]])
        control = saved("six")
        self.assertEqual(set(vectors["qt"]),set(cc.QT))
        for key, case in vectors["qt"].items():
            self.assertEqual(case["input"], control["cases"][key]["input"])
            hist = {int(k):n for k,n in case["counts"].items()}
            self.assertEqual(sum(hist.values()), case["lists"])
            self.assertEqual(sum(k*n for k,n in hist.items()), case["parameters"])
            self.assertEqual(sum(n*(k-1)*(k-2)//2 for k,n in hist.items()), case["avoided_edges"])


if __name__ == "__main__":
    unittest.main()
