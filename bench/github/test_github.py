"""Tests use fixture records only; they never run external builds."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import check
import edits
import occupancy
import report as evidence


class GitHubBuild(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.commands = {"x.cpp.o": ("C++", "SRC/x.cpp", "-O0 -c x.cpp")}
        self.time = self.root / "real-gcc-build.time"
        self.log = self.root / "real-gcc.ninja_log"
        self.time.write_text('Command being timed: "ninja -C real-gcc -j10 all"\n'
                             'Elapsed (wall clock) time (h:mm:ss or m:ss): 1:03.04\n'
                             'Exit status: 0\n')
        self.line = "100\t63010\t1\tx.cpp.o\tabcd\n"
        self.log.write_text("# ninja log v6\n" + self.line + "1\t2\t3\tx.moc\tabcd\n")

    def run_check(self):
        return check.timing(self.root, "real-gcc", self.commands)

    def test_overlapping_compile_commands_count_each_wall_millisecond_once(self):
        spans = {"a": (10, 40), "b": (20, 30), "c": (40, 65), "d": (50, 50)}
        row = occupancy.measure(spans, 2, 80)
        self.assertEqual(row["concurrent_ms"], [25, 45, 10])
        self.assertEqual(row["total_object_ms"], 65)
        self.assertEqual(sum(row["concurrent_ms"]), row["wall_ms"])

    def test_equal_boundaries_and_invalid_compilation_windows(self):
        self.assertEqual(occupancy.measure({"a": (0, 5), "b": (5, 9)}, 1, 10)["concurrent_ms"], [1, 9])
        for intervals in ({}, {"a": (-1, 5)}, {"a": (9, 3)}, {"a": (0, 15)},
                          {"a": (1, 5), "b": (4, 6)}, {"a": (90, 95)}):
            with self.assertRaises(ValueError):
                occupancy.measure(intervals, 1, 10)

    def test_gnu_time_whole_seconds_for_long_builds(self):
        times = occupancy.measure({"a": (1_000, 3_600_350)}, 1, 3_600_000)
        self.assertEqual(times["concurrent_ms"], [650, 3_599_350])
        with self.assertRaises(ValueError):
            occupancy.measure({"a": (3_600_000, 3_601_000)}, 1, 3_600_000)

    def test_elapsed_and_objects(self):
        result = self.run_check()
        self.assertEqual(result["seconds"], 63.04)
        self.assertEqual(result["sum_object_ms"], {"source": 62910})
        self.assertEqual(result["object_count"], 1)
        self.time.write_text(self.time.read_text().replace("1:03.04", "1:01:03.04"))
        self.log.write_text(self.log.read_text().replace("63010", "3663010"))
        self.assertEqual(self.run_check()["seconds"], 3663.04)

    def test_missing_repeated_mixed_failed(self):
        good = self.log.read_text()
        for bad in [good + self.line, good.replace("x.cpp", "y.cpp"), good.replace("63010", "42000")]:
            self.log.write_text(bad)
            with self.assertRaises(ValueError):
                self.run_check()
        self.log.write_text(good)
        self.time.write_text(self.time.read_text().replace("status: 0", "status: 1"))
        with self.assertRaises(ValueError):
            self.run_check()

    def test_equal_warnings_ignore_only_the_build_root_and_order(self):
        for label in ("real-gcc", "real-igcc"):
            lines = [f"/test/{label}/x.cpp: warning: x", "Warning: y", "warning: x",
                     "[8/8 1.234] Building CXX object foo.cpp.o"]
            content = "\n".join(lines if label == "real-gcc" else reversed(lines))
            (self.root / (label + "-build.log")).write_text(content)
        a = check.diagnostics(self.root, "real-gcc")
        b = check.diagnostics(self.root, "real-igcc")
        self.assertEqual(a, b)
        self.assertEqual(a[0]["warnings"], 3)
        self.assertEqual(a[0]["cxx"], 1)

    def test_changed_flag_rejected(self):
        other = {"x.cpp.o": ("C++", "SRC/x.cpp", "-O1 -c x.cpp")}
        series = [(d, {}, "hash") for d in (self.commands, other)]
        with patch.object(check, "plan", side_effect=series):
            with self.assertRaisesRegex(ValueError, "different commands"):
                check.pair(self.root, "real")

    def test_atomic_install_refuses_concurrent_changes(self):
        path = self.root / "test.cpp"
        path.write_bytes(b"v2")
        with self.assertRaises(ValueError):
            edits.install(path, b"v3", b"v1")
        self.assertEqual(path.read_bytes(), b"v2")

    def test_clang_matching_sources_different_options(self):
        (self.root / "runs").mkdir()
        (self.root / "runs/real-clang-build.time").touch()
        clang = {"x.cpp.o": ("C++", "SRC/x.cpp", "-O1 -c x.cpp")}
        details = dict(languages={"C++": 1, "C": 0}, optimization={"-O1": 1})
        with patch.object(check, "plan", return_value=(clang, details, "sha")), \
                patch.object(check, "timing", return_value=dict(seconds=1.5)), \
                patch.object(check, "diagnostics", return_value=(dict(cxx=1, c=0, warnings=0), {})):
            def run():
                return evidence.clang_run(self.root, "real", self.commands, dict(optimization={"-O0": 1}))

            row = run()
            self.assertNotEqual(row["clang_options"], row["gnu_options"])
            self.assertEqual(row["clang"], 1.5)
            clang["x.cpp.o"] = ("C++", "SRC/y.cpp", "-O1 -c y.cpp")
            with self.assertRaisesRegex(ValueError, "source or target"):
                run()

    def test_six_orders_of_three_compilers(self):
        rows = []
        steps = ("cpp", "qml", "header")
        trials = [(0, "idle")] + [(n, step) for n in range(1, 7) for step in steps]
        for i, (n, step) in enumerate(trials + [(0, "restore"), (0, "end")]):
            dirty = step not in ("idle", "end")
            samples = [dict(driver=d, objects=["x.o"] if dirty else [], links=["exe"] if dirty else [],
                            ms={"gcc": 10, "igcc": 9, "clang": 12}[d] + n)
                       for d in edits.order(True, i, n, step)]
            rows.append(dict(round=n, step=step, samples=samples))
        for step in steps:
            orders = {tuple(s["driver"] for s in row["samples"]) for row in rows if row["step"] == step}
            self.assertEqual(len(orders), 6)
        record = dict(project="real", rounds=6, triples=rows)
        result = edits.verify(record)["new_edits"]
        self.assertEqual(result["clang_ms"], 46.5)
        self.assertEqual(result["igcc_ms"], 37.5)
        sample = rows[1]["samples"][-1]
        for key, bad in (("driver", "gcc"), ("objects", ["y.o"]), ("links", []), ("ms", float("inf"))):
            with self.subTest(key=key), patch.dict(sample, {key: bad}), self.assertRaises(ValueError):
                edits.verify(record)

    def test_narrowing_targets_requires_identical_object_and_link_jobs(self):
        def trial(target):
            sample = dict(driver="gcc", objects=["a.o"], links=["exe"])
            return dict(target=target, triples=[dict(round=1, step="cpp", samples=[sample])])

        base = trial("all")
        narrowed = trial(["galleryexample", "contactlistexample"])
        evidence.compare_scopes(base, narrowed)
        for bad in (dict(driver="clang"), dict(objects=["b.o"]), dict(links=[])):
            with patch.dict(narrowed["triples"][0]["samples"][0], bad), self.assertRaises(ValueError):
                evidence.compare_scopes(base, narrowed)

    def test_order_and_different_targets_rejected(self):
        report = dict(project="real", rounds=2, pairs=[])
        for i, step in enumerate(["idle", "cpp", "qml", "header", "cpp", "qml", "header", "restore", "end"]):
            row = dict(round=0 if i in (0, 7, 8) else 1 + (i-1)//3, step=step, samples=[])
            for name in (["gcc", "igcc"] if not i % 2 else ["igcc", "gcc"]):
                dirty = step not in ("idle", "end")
                row["samples"].append(dict(driver=name, ms=2 if name == "gcc" else 1,
                                           objects=["file.o"] if dirty else [], links=["app"] if dirty else []))
            report["pairs"].append(row)
        self.assertEqual(edits.verify(report)["new_edits"]["speedup"], 2)
        pair = report["pairs"][3]["samples"]
        pair.reverse()
        with self.assertRaises(ValueError):
            edits.verify(report)
        pair.reverse()
        pair[0]["objects"] = ["other.o"]
        with self.assertRaises(ValueError):
            edits.verify(report)


if __name__ == "__main__":
    unittest.main()
