#!/usr/bin/env python3
import contextlib
import copy
import io
import json
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

import screen
import timing
import verify


EXPECTED = {(n, "syntax") for n in verify.PROJECTS}


def simulate(data, ratio, *, aa=False):
    data = copy.deepcopy(data)
    a, b = data["labels"]
    if aa:
        data["frontends"][b] = data["frontends"][a]
    for row in data["trials"]:
        for sample in row["samples"]:
            factor = ratio if isinstance(ratio, float) else ratio[sample["order"][0]]
            for metric in ("cpu_ms", "wall_ms"):
                sample[b][metric] = sample[a][metric]*factor
        row["stats"] = timing.summarize(row["samples"], data["labels"])
    return data


class Screen(unittest.TestCase):
    def setUp(self):
        self.data = verify.read("syntax")

    def test_known_candidate(self):
        row = screen.screen(self.data, EXPECTED)
        self.assertTrue(row["advance"])
        self.assertEqual(row["metrics"]["wins"], 39)
        self.assertEqual(row["metrics"]["runs"], 40)

    def test_deny_small_or_slower(self):
        for factor in (0.995, 1., 1.014):
            self.assertFalse(screen.screen(simulate(self.data, factor), EXPECTED)["advance"])

    def test_launch_order(self):
        trial = simulate(self.data, {"control": 0.8, "skip": 1.01})
        row = screen.screen(trial, EXPECTED)
        self.assertFalse(row["advance"])
        self.assertIn("one launch order does not improve", row["issues"])

    def test_calibration(self):
        reference = simulate(self.data, 1.03, aa=True)
        self.assertFalse(screen.screen(simulate(self.data, 0.98), EXPECTED, reference=reference)["advance"])
        with self.assertRaisesRegex(ValueError, "expected A/A"):
            screen.screen(self.data, EXPECTED, reference=self.data)
        reference["trials"][0]["sha256"] = "8"*64
        with self.assertRaisesRegex(ValueError, "different A/A corpus"):
            screen.screen(self.data, EXPECTED, reference=reference)

    def test_missing_project(self):
        self.data["trials"].pop()
        with self.assertRaisesRegex(ValueError, "inventory"):
            screen.screen(self.data, EXPECTED)

    def test_ignore_synthetic(self):
        trial = simulate(self.data, 1.1)
        first, second = trial["labels"]
        order = [first, second]
        rng = random.Random(trial["seed"])
        for i in range(len(trial["trials"])*trial["rounds"]//2):
            rng.shuffle(order)
            order.reverse()
        extra = simulate(self.data, 0.001)["trials"][0]
        extra.update(name="artificial", role="stress")
        for i, sample in enumerate(extra["samples"]):
            if i % 2:
                order.reverse()
            else:
                rng.shuffle(order)
            sample["order"] = order.copy()
        trial["trials"].append(extra)
        report = screen.screen(trial, EXPECTED)
        self.assertFalse(report["advance"])
        self.assertEqual(report["metrics"]["wins"], 0)

    @patch("screen.subprocess.run")
    def test_then(self, invoke):
        invoke.return_value.returncode = 42
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()):
            f = Path(temp)/"report.json"
            f.write_text(json.dumps(self.data))
            for args, expected_calls, code in [(["--minimum-percent", "25"], 0, 3), ([], 1, 42)]:
                self.assertEqual(screen.main([str(f), *args, "--then", "check", "--all", "a b"]), code)
                self.assertEqual(invoke.call_count, expected_calls)
            invoke.assert_called_once_with(["check", "--all", "a b"], check=False)


if __name__ == "__main__":
    unittest.main()
