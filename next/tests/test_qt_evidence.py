# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest

import qt_ctest
import qt_build
import qt_reference
import qt_tree
import qt_scope


class QtEvidence(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.path = Path(self.work.name)

    def test_ordered_audit(self):
        a, b = [self.path/name for name in ("gcc", "igcc")]
        for folder in (a, b):
            folder.mkdir()
            (folder/"small.o").write_bytes(b"same")
            (folder/"large.o").write_bytes(folder.name.encode()*100)

        class Listings:
            def map(self, fn, tasks):
                self.tasks = tasks
                return ((folder/name).read_bytes() for folder, name in tasks)

        pool = Listings()
        initial = [("small.o", None, ["a", "b"]), ("unchanged.o", 0, ["c", "c"]),
                   ("normalized.o", 1, ["d", "e"]), ("large.o", None, ["f", "g"])]
        result = qt_tree.finish_classification(pool, (a, b), initial)
        self.assertEqual([r[1] for r in result], [2, 0, 1, 3])
        self.assertEqual([(r[0], r[2]) for r in result], [(r[0], r[2]) for r in initial])
        self.assertEqual(pool.tasks, [(a, "large.o"), (b, "large.o"), (a, "small.o"), (b, "small.o")])
        self.assertEqual(qt_tree.finish_classification(pool, (a, b), []), [])

    def test_suite(self):
        names = qt_ctest.selected()
        xml = '<testsuite tests="24" failures="0">' + ''.join(
            f'<testcase name="{test}" time="0.001" status="run"></testcase>' for test in names
        ) + "</testsuite>"
        path = self.path/"test.xml"
        path.write_text(xml)
        self.assertEqual(qt_ctest.read_suite(path)["passed"], names)
        for old, new in [('failures="0"', 'failures="1"'), ('status="run"', 'status="skip"'),
                         (names[0]+'"', names[1]+'"'), ('</testcase>', '<failure/></testcase>'),
                         ('time="0.001"', 'time="nan"')]:
            with self.subTest(new=new):
                path.write_text(xml.replace(old, new, 1))
                with self.assertRaises(ValueError):
                    qt_ctest.read_suite(path)

    def test_difference_selection(self):
        gcc = dict(timing=dict(object_count=1))
        igcc = dict(timing=dict(object_count=1), package=dict(driver="igcc", cc1="1"*64, cc1plus="2"*64))
        summaries = [gcc, igcc]
        reports = []
        for name, data in zip(qt_tree.DRIVERS, summaries):
            path = self.path/f"real-{name}-summary.json"
            qt_build.save(path, data)
            reports.append(path)
        stages = dict.fromkeys(qt_tree.KINDS, 0)
        stages[qt_tree.KINDS[-1]] = 1
        result = dict(schema=2, summaries=list(map(qt_build.sha, reports)), stages=stages,
                      listing_examples=["core.o"], differences={"core.o": ["a"*64, "b"*64]},
                      exports=[dict(driver=d, only_here=0, count=1201, digest="f"*64)
                               for d in qt_tree.DRIVERS])
        with redirect_stdout(io.StringIO()):
            qt_tree.verify(result, reports, summaries)
            result["differences"].clear()
            with self.assertRaises(ValueError):
                qt_tree.verify(result, reports, summaries)
            replay = dict(schema=1, summary=qt_build.sha(reports[1]),
                          reference=dict(cc1="4"*64, cc1plus="5"*64),
                          objects={"core.o": ["a"*64, "a"*64]})
            qt_reference.verify(replay, reports[1])
            for pair in (["a"*64, "c"*64], ["z"*64, "z"*64]):
                replay["objects"]["core.o"] = pair
                with self.assertRaises(ValueError):
                    qt_reference.verify(replay, reports[1])

    def test_same_jobs_in_both_target_scopes(self):
        path = Path(__file__).parents[1]/"results/qt6/ryzen/scope.json"
        blocks = json.loads(path.read_bytes())["blocks"]
        with redirect_stdout(io.StringIO()):
            summary = qt_scope.summarize(blocks, qt_scope.edits.ALL)
        self.assertEqual(len(summary["selected", "igcc", "header"]), 12)
        for change in ("order", "targets", "work"):
            bad = deepcopy(blocks)
            if change == "order":
                bad[0]["triples"][2]["samples"].reverse()
            elif change == "targets":
                bad[2]["target"] = "all"
            else:
                for row in bad[1]["triples"]:
                    if row["step"] == "cpp":
                        for sample in row["samples"]:
                            sample["objects"] = [qt_scope.ROOT+"unrelated.o"]
            with self.subTest(change=change), self.assertRaises(ValueError):
                qt_scope.summarize(bad, qt_scope.edits.ALL)

    def test_invalid_plans(self):
        src = Path(__file__).resolve().parents[1]/"results/qt6/intel"
        control, test = (src/f"real-{name}-summary.json" for name in qt_tree.DRIVERS)
        original = json.loads(test.read_text())
        with redirect_stdout(io.StringIO()):
            qt_build.compare([control, test])
            for field, bad in (("cache", True), ("pch", 0), ("unity", True), ("jobs", 3),
                               ("flags", "a"*64), ("logs", {}), ("warning_set", "")):
                path = self.path/field
                qt_build.save(path, original | {field: bad})
                with self.subTest(change=field), self.assertRaises(ValueError):
                    qt_build.compare([control, path])
            for field, key, bad in (("package", "mold", "a"*64), ("package", "libstdcpp", "a"*64),
                                    ("plan", "commands", 800), ("timing", "object_count", 320),
                                    ("timing", "seconds", 20)):
                path = self.path/key
                trial = deepcopy(original)
                trial[field][key] = bad
                qt_build.save(path, trial)
                with self.subTest(change=key), self.assertRaises(ValueError):
                    qt_build.compare([control, path])


if __name__ == "__main__":
    unittest.main()
