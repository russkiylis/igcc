#!/usr/bin/env python3
"""Offline checks for the zlib and Qt measurements and the Qt protocol."""
from copy import deepcopy
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import shlex
from statistics import median
import tempfile
import unittest
from unittest.mock import patch

import experiment as e
import qt
import report


class Measurements(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="qt-check-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def test_arm_measurements(self):
        raw = (e.HERE/"data/inode-arm64.json").read_bytes()
        self.assertEqual(e.digest(raw), "5b6c62fc2d6eef449af7555b285c7af77f4456faa5edadaf46af3b79af2a12cb")
        self.assertFalse(any(t in raw for t in (b"/", b"@", b"\\")))
        data = json.loads(raw)
        report.check(data)
        self.assertEqual((data["planned_md"], data["rounds"], data["pch"]), (16, 6, False))
        groups = data["trials"][1:]
        for g in groups:
            for mode, counts in [("cpp", [1, 0, 8]), ("depend", [9, 0, 0])]:
                actual = g[mode]["conditional"]["counters"]
                self.assertEqual([actual[k] for k in e.COUNTERS], counts)
            self.assertEqual(g["depend"]["cold"]["inode_before_kib"], 0)
            self.assertEqual(g["reuse"]["cold"]["inode_before_kib"], 5761)
        for scope, expected in ((groups, -42.57), (groups[1:], -41.45)):
            ratios = [g["cpp"]["conditional"]["ms"]/g["depend"]["conditional"]["ms"] for g in scope]
            self.assertTrue(all(v < 1 for v in ratios))
            self.assertEqual(round((median(ratios)-1)*100, 2), expected)

    def check_qt_archive(self, filename, sha256, *, machine, cpus, jobs, rounds, units):
        raw = (e.HERE/"data"/filename).read_bytes()
        self.assertEqual(e.digest(raw), sha256)
        self.assertNotRegex(raw, rb"/(?:home|Users|private|var/tmp|tmp)/|@|://|(?:\d+\.){3}\d+")
        data = json.loads(raw)
        qt.check(data)
        self.assertEqual((data["machine"], data["config"], data["cpus"], data["jobs"]),
                         (machine, "Debug", cpus, jobs))
        self.assertEqual((data["warmup"], data["rounds"], data["units"], data["selected"]),
                         (1, rounds, units, 1))
        self.assertEqual(data["commands"]["ninja"], ["ninja", "-d", "keepdepfile", "-j", str(jobs), "edit"])
        self.assertTrue({"-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON", "-DEDIT_PCH=OFF",
                         "-DCMAKE_UNITY_BUILD=OFF", "-DPLOT_HEADERS=$LAB/plot"}
                        <= set(data["commands"]["configure"]))
        plan = [shlex.split(line) for line in data["commands"]["plan"]]
        compiles = [args for args in plan if "-c" in args]
        self.assertEqual(len(compiles), units+1)  # includes moc
        self.assertEqual(sum("-DHAVE_QCUSTOMPLOT" in args for args in compiles), units-1)
        for args in compiles:
            self.assertTrue({"$CXX", "-pipe", "-MD", "-MF", "-std=c++20", "-g"} <= set(args))
        self.assertEqual(sum("-fuse-ld=mold" in args for args in plan), 1)

        # Regenerate inputs and expected outputs independently of the stored
        # "expected" field. qt.check compared all modes with the GNU baseline.
        for serial, group in enumerate(data["trials"], 1):
            case = qt.Case(self.root/f"source{serial}", units, 1)
            self.assertEqual(case.create(), data["initial"])
            self.assertEqual({Path(a[a.index("-o")+1]).name for a in compiles}, qt.target_objects(case))
            for step in qt.STEPS:
                case.change(step, serial)
                self.assertEqual(group["gcc"][step]["output"], case.expected())
            self.assertEqual(group["cpp"]["conditional"]["counters"],
                             dict(zip(e.COUNTERS, (1, 0, units))))

        groups = data["trials"][data["warmup"]:]
        for step in qt.STEPS:
            n = rounds * (1 if step == "body" else units+1)
            for mode in ("depend", "cpp"):
                hits = rounds*units if (mode, step) == ("cpp", "conditional") else 0
                actual = [sum(g[mode][step]["counters"][k] for g in groups) for k in e.COUNTERS]
                self.assertEqual(actual, [n-hits, 0, hits])
        return data, groups

    def test_arm_qt_measurements(self):
        data, groups = self.check_qt_archive(
            "qt-arm64.json", "66b730a4b51296de07ac95e4583760a214dbd7d6eef7f109bb4a759af6cce5b6",
            machine="aarch64", cpus=4, jobs=4, rounds=2, units=9)
        zlib = json.loads((e.HERE/"data/inode-arm64.json").read_bytes())
        for key, value in zlib["compiler"].items():
            self.assertEqual(data["compiler"][key], value)
        for step in qt.STEPS:
            wins = sum(g["cpp"][step]["ms"] < g["depend"][step]["ms"] for g in groups)
            self.assertEqual(wins, 2 if step == "conditional" else 1)
        times = {m: median(g[m]["conditional"]["ms"] for g in groups) for m in qt.MODES}
        self.assertEqual(round(times["depend"]/times["cpp"], 2), 3.77)
        self.assertEqual(round(times["gcc"]/times["cpp"], 2), 3.47)

    def test_amd64_qt_measurements(self):
        data, groups = self.check_qt_archive(
            "qt-amd64.json", "3adc585c03b2236823674a999786695f2bfeb832c2c4d7558dd02e2bacd88442",
            machine="x86_64", cpus=12, jobs=6, rounds=4, units=17)
        arm = json.loads((e.HERE/"data/qt-arm64.json").read_bytes())
        for key in ("tools", "script", "modes", "config"):
            self.assertEqual(data[key], arm[key])
        for key in ("source", "patch", "package", "qcustomplot"):
            self.assertEqual(data["compiler"][key], arm["compiler"][key])

        for step, percent in zip(qt.STEPS, (18.13, 17.79, -63.71, 18.34)):
            ratios = [g["cpp"][step]["ms"]/g["depend"][step]["ms"] for g in groups]
            self.assertTrue(all(r < 1 if step == "conditional" else r > 1 for r in ratios))
            self.assertEqual(round((median(ratios)-1)*100, 2), percent)
        times = {m: median(g[m]["conditional"]["ms"] for g in groups) for m in qt.MODES}
        self.assertEqual(round(times["depend"]/times["cpp"], 2), 2.76)
        self.assertEqual(round(times["gcc"]/times["cpp"], 2), 3.15)
        totals = {m: [sum(row["ms"] for row in g[m].values()) for g in groups] for m in qt.MODES}
        self.assertEqual([round(median(totals[m])/1000, 3) for m in ("gcc", "none", "depend", "cpp")],
                         [42.212, 36.519, 36.910, 34.349])
        ratios = [a/b for a, b in zip(totals["cpp"], totals["depend"])]
        self.assertEqual(round((median(ratios)-1)*100, 2), -6.92)
        for mode, cpu, kib in (("depend", 174.312, 26072), ("cpp", 152.731, 18272)):
            costs = [sum(r["cpu_ms"] for r in g[mode].values()) for g in groups]
            self.assertEqual(round(median(costs)/1000, 3), cpu)
            self.assertEqual(median(g[mode]["all"]["kib"] for g in groups), kib)

    def test_one_line_edits(self):
        case = qt.Case(self.root/"src", 9, 2)
        case.create()
        self.assertEqual(case.expected(), 6410)
        files = sorted(case.path.glob("channel*.cpp"))
        self.assertEqual(len(files), 8)
        for i, source in enumerate(files):
            contents = source.read_text()
            self.assertIn(qt.HEADER, contents)
            self.assertEqual("define IGCC_SELECTED" in contents, i < 2)
        self.assertIn(qt.HEADER, (case.path/"worker.hpp").read_text())
        self.assertIn("headerExtra", (case.path/"main.cpp").read_text())
        for step, field, delta in [("body", "channel00003.cpp", 128),
                                   ("conditional", "IGCC_FACTOR", 10), ("all", "IGCC_EXTRA", 76)]:
            value = case.expected()
            before = {p.name: p.read_text() for p in case.path.iterdir()}
            case.change(step, 2)
            self.assertEqual(case.expected()-value, delta)
            changed = [p for p in case.path.iterdir() if before[p.name] != p.read_text()]
            self.assertEqual([p.name for p in changed], [field if step == "body" else qt.HEADER])
            if step != "body":
                first, second = before[qt.HEADER].splitlines(), changed[0].read_text().splitlines()
                differences = [b for a, b in zip(first, second) if a != b]
                self.assertEqual(len(differences), 1)
                self.assertIn(field, differences[0])

    def test_missing_dependency(self):
        obj = self.root/"CMakeFiles/edit.dir/main.cpp.o"
        obj.parent.mkdir(parents=True)
        obj.write_bytes(b"placeholder")
        dep = obj.with_suffix(".o.d")
        dep.write_text("main.cpp.o: main.cpp worker.hpp\n")
        with self.assertRaisesRegex(ValueError, "shared header missing"):
            qt.object_snapshot(self.root)
        dep.write_text("main.cpp.o: main.cpp worker.hpp \\\n  src/cache-gain.hpp\n")
        self.assertIn("main.cpp.o", qt.object_snapshot(self.root)[0])

    def test_portable_commands(self):
        case = qt.Case(self.root/"src", 9, 1)
        case.create()
        out = self.root/"build"
        marker = out/"CMakeFiles/3.31/CMakeCXXCompiler.cmake"
        marker.parent.mkdir(parents=True)
        marker.write_text('set(CMAKE_CXX_COMPILER_ID "GNU")\n')
        variants = []
        for driver in (Path("/usr/bin/g++"), self.root/"driver/build/ig++"):
            lines = [f"{driver} -pipe -MD -MF {o}.d -o {o} -c {case.path}/{o[:-2]}"
                     for o in sorted(qt.target_objects(case))]
            lines.append(f": && {driver} -fuse-ld=mold -o edit && :")
            with patch.object(qt, "call", side_effect=["", "\n".join(lines)]):
                variants.append(qt.configure(self.root, case, out, driver, {}, "Debug", self.root/"plot"))
            self.assertNotIn(str(self.root), json.dumps(variants[-1]))
        self.assertEqual(*variants)

    def test_reject_unverified_outputs(self):
        # Synthetic records only. Simulate a single meaningful header consumer.
        case = qt.Case(self.root/"src", 9, 1)
        names = sorted(qt.target_objects(case))
        mode = "cpp"
        rows, hashes = {}, {}
        for step, value in zip(qt.STEPS, (6406, 6534, 6536, 6612)):
            targets = [qt.channel(case.local)] if step == "body" else names
            delta = [qt.channel(0)] if step == "conditional" else targets
            for name in delta:
                hashes[name] = e.digest((name+step).encode())
            counters = [len(delta), 0, len(targets)-len(delta)]
            rows[step] = dict(ms=1, cpu_ms=2, link_ms=1, output=value, expected=value,
                              executed=targets, objects=hashes.copy(), dependencies=dict.fromkeys(names, "1"*64),
                              counters=dict(zip(e.COUNTERS, counters)))
        qt.check_trial(mode, rows, case)
        for key, bad, error in (("executed", [qt.channel(0)], "wrong build scope"),
                                ("output", 0, "wrong output"),
                                ("objects", rows["body"]["objects"], "wrong changed objects"),
                                ("dependencies", {}, "missing hash"),
                                ("cpu_ms", float("inf"), "invalid time"),
                                ("counters", dict(zip(e.COUNTERS, [0, 0, 10])), "changed objects reused")):
            damaged = deepcopy(rows)
            damaged["conditional"][key] = bad
            with self.assertRaisesRegex(ValueError, error):
                qt.check_trial(mode, damaged, case)

        plan = [f"$CXX -MD -pipe -MF {n}.d -o {n} -c {n[:-2]}" for n in names]
        plan.append("$CXX -fuse-ld=mold -o edit")
        data = dict(schema="igcc-qt-cache-1", pch=False, unity=False, units=9, selected=1,
                    rounds=2, trials=[], commands={"plan": plan})
        for order in e.schedule(qt.MODES, 2):
            group = {}
            for variant in order:
                copy = deepcopy(rows)
                if variant != "cpp":
                    for sample in copy.values():
                        n = len(sample["executed"]) if variant == "depend" else 0
                        sample["counters"] = dict(zip(e.COUNTERS, (n, 0, 0)))
                group[variant] = copy
            data["trials"].append(group)
        output = io.StringIO()
        with redirect_stderr(output):
            qt.summarize(data)
        self.assertIn("2 0 18", output.getvalue())  # excludes the warm-up
        with self.assertRaisesRegex(ValueError, "invalid protocol"):
            qt.check(data | {"pch": True})
        data["trials"][1]["cpp"]["body"]["dependencies"][qt.MOC] = "3"*64
        with self.assertRaisesRegex(ValueError, "inconsistent dependencies"):
            qt.check(data)


if __name__ == "__main__":
    unittest.main()
