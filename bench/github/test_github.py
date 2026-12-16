"""Tests use fixture records only; they never run external builds."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import check
import edits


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
