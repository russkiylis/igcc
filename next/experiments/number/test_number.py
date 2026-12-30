# SPDX-License-Identifier: GPL-3.0-or-later
"""Check archived cases, compiler identities and medians without a compiler."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
ARCHIVE = "689f31aa859f1b2056a3a8cfe198689643e85858bfadcfb1719e1ca568af5811"


def local_module(stem):
    spec = importlib.util.spec_from_file_location("number_" + stem, HERE/(stem + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


generator, bench, probes = [local_module(name) for name in ("generate", "time_number", "probe")]


class Archived(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        payload = (HERE/"results/mac.json").read_bytes()
        if sha256(payload).hexdigest() != ARCHIVE:
            raise ValueError("archive changed")
        cls.data = json.loads(payload)
        cls.a, cls.b = cls.data["runs"]

    def test_scope_and_dialect_gate(self):
        with self.assertRaises(ValueError):
            generator.render(b"not gcc 16.2")
        prefix = generator.FAST
        self.assertIn("cxx_dialect > cxx14", prefix)
        self.assertIn("CPP_NUMBER", prefix)
        self.assertLess(prefix.index("cp_parser_global_scope_opt (parser, false)"),
                        prefix.index("goto general_expr"))
        self.assertEqual(generator.PIN, self.data["source"])

    def test_case_count(self):
        counts = self.data["diagnostics"]["counts"]
        self.assertEqual(counts["local_success"], sum(int(t[-1]) for t in probes.cases(None)))
        self.assertEqual(counts["local_error"], sum(int(not t[-1]) for t in probes.cases(None)))
        self.assertEqual(counts["gnu_success"] + counts["gnu_error"], 447)

    def test_pairs(self):
        self.assertEqual(self.a["images"], self.b["images"])
        self.assertNotEqual(self.a["images"]["base"], self.a["images"]["number"])
        qt_rows = []
        for run, n, order in ((self.a, 12, bench.TASKS), (self.b, 8, bench.TASKS[::-1])):
            self.assertEqual(tuple(run["cases"]), order)
            for key, case in run["cases"].items():
                self.assertEqual(len(case["rows"]), n)
                for i, row in enumerate(case["rows"]):
                    self.assertEqual(list(row), ["base", "number"][::1 if i % 2 == 0 else -1])
                    for timing in row.values():
                        self.assertEqual(len(timing), 2)
                        self.assertTrue(all(type(x) is int and x > 0 for x in timing))
                if key in bench.QT:
                    qt_rows.extend(case["rows"])
                else:
                    self.assertEqual(case["input"], sha256(bench.synthetic(key)).hexdigest())
                for field in ("input", "products"):
                    self.assertEqual(case[field], self.a["cases"][key][field])
        for key, wins, ratio in (("numbers", 20, 0.85448), ("types", 11, 0.99193),
                                 ("state", 13, 0.97685), ("image", 9, 1.03207),
                                 ("instance", 9, 1.00830)):
            rows = self.a["cases"][key]["rows"] + self.b["cases"][key]["rows"]
            metrics = bench.summarize(rows)["wall"]
            self.assertEqual(metrics["wins"], wins)
            self.assertAlmostEqual(metrics["median_ratio"], ratio, places=5)
        self.assertEqual(bench.summarize(qt_rows)["wall"]["wins"], 31)
        self.assertEqual(len(qt_rows), 60)


if __name__ == "__main__":
    unittest.main()
