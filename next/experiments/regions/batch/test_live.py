# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the inspection gates and cross-series evidence without GCC or Qt."""
from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import live
    import verify_live as evidence
finally:
    sys.path.pop(0)


# These functions stand in for direct.get. live.instrument binds the inspect
# global in their isolated namespace exactly as it does for the real get.
def mixed(folder, key, header):
    if key == 0:
        return None
    return inspect((key,), b"deps", header)


def late_miss(folder, key, header):
    inspect((key,), b"deps", header)
    return None


def double_check(folder, key, header):
    inspect((key,), b"deps", header)
    return inspect((key,), b"deps", header)


def wrong_header(folder, key, header):
    return inspect((key,), b"deps", None)


def double_fill(folder, key, dep, header, events, search, output):
    inspect((key,), dep, header)
    inspect((key,), dep, header)


class Dispatch(unittest.TestCase):
    def setUp(self):
        self.tool = SimpleNamespace(source=Path("selected"), folder=Path("cache"))
        self.enterContext(patch.object(live, "action", lambda tool, i: i))

    def test_one_batch_per_version(self):
        with patch.object(live.direct, "get", mixed), patch.object(live.shared, "_Batch") as batch:
            for expected in (1, 2):
                jobs, calls, _ = live.lookup(self.tool, True)
                self.assertEqual(batch.call_count, expected)
                self.assertEqual(jobs[0], (0, None))
                self.assertEqual(calls, 3)
                self.assertEqual([a.args[0].names for a in batch.return_value.inspect.call_args_list],
                                 [(1,), (2,), (3,)] * expected)

    def test_reject_late_or_duplicate_work_before_any_publication(self):
        with patch.object(live.direct, "inspect"), patch.object(live.shared, "_Batch"):
            for pooled in (False, True):
                for replacement in (late_miss, double_check, wrong_header):
                    with self.subTest(pooled=pooled, case=replacement.__name__):
                        with patch.object(live.direct, "get", replacement), self.assertRaises(ValueError):
                            live.lookup(self.tool, pooled)

    def test_original_keeps_its_inspector(self):
        with patch.object(live.direct, "get", mixed), patch.object(live.direct, "inspect") as original:
            with patch.object(live.shared, "_Batch") as batch:
                live.lookup(self.tool, True)
                original.assert_not_called()
                live.lookup(self.tool, False)
                batch.assert_called_once()
                self.assertEqual(original.call_count, 3)

    def test_reject_double_fill_before_second_read(self):
        self.tool.compile = lambda i, base: (3, b"assembly", b"deps", b"events")
        with patch.object(live.direct, "put", double_fill), patch.object(live, "read", return_value=(b"", None)):
            with patch.object(live.direct, "inspect") as original, self.assertRaisesRegex(ValueError, "duplicate"):
                live.publish(self.tool, 0, "key", None)
            original.assert_called_once()


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = evidence.load(HERE/"results"/"mac-live.json")

    def test_balanced_pairs(self):
        result = evidence.verify(self.report)
        self.assertEqual((result["fresh_controls"], result["traced_fills"]), (80, 28))
        self.assertEqual(result["new_headers"]["pairs"], 6)
        self.assertEqual(result["return_header"]["pairs"], 2)
        self.assertEqual(result["initial"]["pairs"], 2)
        self.assertEqual(set(result["by_amount"]), {"317", "421", "597"})

    def test_metrics_in_both_languages(self):
        doc = (HERE/"LIVE.md").read_text(encoding="utf-8")
        for tag, archive in evidence.archives().items():
            with self.subTest(host=tag):
                self.assertEqual((archive["fresh_controls"], archive["traced_fills"]), (80, 28))
                new = archive["new_headers"]
                self.assertEqual(new["pairs"], 6)
                self.assertEqual(new["candidate_ns"]["shared_faster"], 6)
                for key in ("inspection_ns", "lookup_ns", "trace_ns", "candidate_ns"):
                    row = new[key]
                    values = [f"{row[k]/1e6:,.2f}" for k in
                              ("original_ns", "shared_ns", "paired_saving_ns")]
                    values.append(f'{row["shared_over_original"]:.3f}')
                    cells = "| " + " | ".join(values) + " |"
                    self.assertEqual(doc.count(cells), 1)
                    self.assertEqual(doc.count(cells.translate(str.maketrans(",.", " ,"))), 1)
                if tag == "amd":
                    percentage = 100 * (1 - new["candidate_ns"]["shared_over_original"])
                    self.assertIn(f"{percentage:.2f}%", doc)
                    self.assertIn(f"{percentage:.2f}%".replace(".", ","), doc)

    def test_parent_substitution(self):
        report = evidence.load(HERE/"results/amd-live.json")
        parent = evidence.load(HERE.parent/"results/amd-direct.json")
        for name in ("images", "command", "input", "deps", "cwd"):
            with self.subTest(target=name):
                d = deepcopy(parent)
                if name == "images":
                    d["images"]["base_cc1plus"] = "0"*64
                if name == "command":
                    d["commands"][evidence.FILES[0]]["trial"] = "0"*64
                if name == "input":
                    d["inputs"][evidence.FILES[0]] = "0"*64
                if name == "deps":
                    for row in d["rows"]:
                        row[-1]["deps"] = "0"*64
                if name == "cwd":
                    d["cwd"] = report["cwd"]
                with self.assertRaises(ValueError):
                    evidence.verify_archive(report, d, "object")

    def test_corrupt_record(self):
        for group, key, value in (
            ("root", "pairs", True), ("scripts", "direct.py", "0"*64),
            ("series", "mode", "original"), ("row", "get_checks", 4),
            ("row", "amount", 311), ("row", "inspection_ns", 0),
            ("row", "candidate_ns", 10), ("row", "lookup_ns", -1),
            ("miss", "fill_checks", 0), ("miss", "trace_ns", 0),
            ("miss", "output", "0"*64), ("hit", "deps", "a"*64),
            ("hit", "trace_ns", 1), ("hit", "control_ns", 0),
            ("hit", "decision", "exact"), ("hit", "fill_checks", 1),
        ):
            with self.subTest(group=group, key=key):
                d = deepcopy(self.report)
                series = d["series"][2]
                row = series["versions"][2]
                target = dict(root=d, scripts=d["scripts"], series=series, row=row,
                              miss=row["outputs"][0], hit=row["outputs"][3])
                target[group][key] = value
                with self.assertRaises(ValueError):
                    evidence.verify(d)

    def test_repeat_must_match_first_even_if_shared_and_original_agree(self):
        d = deepcopy(self.report)
        for series in d["series"]:
            series["versions"][-1]["outputs"][0]["output"] = "1"*64
        with self.assertRaises(ValueError):
            evidence.verify(d)

    def test_object_report_requires_two_distinct_frontends_and_correct_recipe(self):
        # Synthetic shape only. No assertion of a native compiler measurement.
        d = deepcopy(self.report)
        d["kind"] = "object"
        d["images"].update(base_cc1plus="b"*64, trace_cc1plus="e"*64)
        commands = evidence.recipe(Path("/control"), Path("/traced"), private=Path("/private-headers"))
        d["commands"] = {name: {key: record[key] for key in ("base", "trial")}
                         for name, record in commands.items()}
        evidence.verify(d, commands=commands)
        with self.assertRaises(ValueError):
            evidence.verify(d, commands=evidence.recipe(Path("/control"), Path("/traced")))
        d["images"]["trace_cc1plus"] = d["images"]["base_cc1plus"]
        with self.assertRaises(ValueError):
            evidence.verify(d, commands=commands)

    def test_pair_ratios_and_reversed_order(self):
        d = deepcopy(self.report)
        for series, value in zip(d["series"], (12, 6, 9, 9)):
            for row in series["versions"][1:4]:
                row["inspection_ns"] = value
        checks = evidence.verify(d)["new_headers"]["inspection_ns"]
        self.assertEqual(checks["shared_faster"], 3)
        self.assertEqual(checks["paired_saving_ns"], 3)
        self.assertEqual(checks["shared_over_original"], .75)


if __name__ == "__main__":
    unittest.main()
