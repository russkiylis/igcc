# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from pathlib import Path
import json
from tempfile import TemporaryDirectory
import os
import subprocess
import unittest

import generate as g


def model(folder, root=None, sanitize=False):
    (folder/"leaf").mkdir()
    cmd = ["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-O2"]
    if root is not None:
        units = g.render(root, "base")
        before, old, extra = g.helper(units["ggc-common"])
        (folder/"generated.inc").write_text(before + old + "\n" + extra[extra.index("static bool\nigcc_remaining"):])
        cmd += ["-DWITH_GCC", "-I", folder]
        trial = g.render(root, "trial")
        if any(trial[k] == units[k] for k in units):
            raise ValueError("no change")
    if sanitize:
        cmd += ["-fsanitize=address,undefined", "-fno-omit-frame-pointer"]
    subprocess.run([*cmd, g.HERE/"model.cc", "-o", folder/"test"], cwd=folder, check=True)
    subprocess.run([folder/"test"], cwd=folder, check=True, timeout=10)


class Reports(unittest.TestCase):
    def test_preserve_limits(self):
        import controls
        rows = json.loads((g.HERE/"controls.json").read_bytes())
        for doc, scenario in zip(rows, controls.SCENARIOS, strict=True):
            self.assertIs(controls.check(doc,scenario),doc)
            for field in doc["gc_ms"]:
                with self.subTest(scenario=scenario, field=field), self.assertRaises(ValueError):
                    variant = deepcopy(doc)
                    variant["gc_ms"][field] = (0 if variant["gc_ms"][field] else 10)
                    controls.check(variant,scenario)
        rows[-1]["plugin"][0] += 1
        with self.assertRaises(ValueError):
            controls.check(rows[-1],"visible")

    def test_time_and_capacity(self):
        import measurements
        doc = json.loads((g.HERE/"parallel.json").read_bytes())
        self.assertTrue(measurements.check(doc,monitored=True,parallel=True))
        for mutate in (lambda d:d.update(stock=False),
                       lambda d:d["images"].update(trial=d["images"]["base"]),
                       lambda d:d["sampled"]["base"].pop(),
                       lambda d:d["gc"]["trial"].reverse(),
                       lambda d:d["names"].pop(),
                       lambda d:d["results"][1].update(policy="base")):
            with self.assertRaises(ValueError):
                data = deepcopy(doc)
                mutate(data)
                measurements.check(data,monitored=True,parallel=True)


class Timing(unittest.TestCase):
    def test_one_wall_column(self):
        from compare import gc_report_ms
        start = b"\nTime variable                       wall           GGC\n"
        end = b" TOTAL    : 24.19    2101M\n"
        row = b" garbage collection               :   1.42 (  6%)      0  (  0%)\n"
        self.assertEqual(gc_report_ms(start+row+end),1420)
        self.assertEqual(gc_report_ms(start+end),0)
        for wrong in (row+end, start+row, start+row+row+end,
                      start.replace(b"wall",b"usr sys wall")+row+end,
                      start+row.replace(b"1.42",b"1.4x")+end):
            with self.assertRaises(ValueError):
                gc_report_ms(wrong)


class Budget(unittest.TestCase):
    def test_bounds(self):
        raw = os.environ.get("IGCC_DEFER_SOURCE")
        with TemporaryDirectory() as path:
            model(Path(path).resolve(), Path(raw).resolve() if raw else None,
                  os.environ.get("IGCC_DEFER_SANITIZE") == "1")

    def test_source_mismatch(self):
        for text in ("", g.START, g.BUDGET+g.END, g.START+g.BUDGET+g.END):
            with self.assertRaises(ValueError):
                g.helper(text)


if __name__ == "__main__":
    unittest.main()
