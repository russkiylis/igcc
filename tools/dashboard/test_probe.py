#!/usr/bin/env python3
"""All inputs are synthetic, including /proc and /sys in unit tests."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import probe
else:
    import probe


class ProbeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.lab = self.base/"lab"
        self.lab.mkdir()
        for name in ("PROC", "SYS"):
            root = self.base/name
            root.mkdir()
            replace = patch.object(probe, name, root)
            replace.start()
            self.addCleanup(replace.stop)
        self.now = 1700000000

    def put(self, name, content="", root=None):
        p = (root or self.lab)/name
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text(content)
        self.now += 1
        os.utime(p, (self.now, self.now))
        return p

    def progress(self, machine="x86", jobs=()):
        return probe.progress(self.lab, machine, jobs, self.now)

    def test_fleet_progress_uses_fixed_vocabulary(self):
        log = "box/build/results/fleet01.log"
        stamp = "2026-12-16T21:00:02+00:00 "
        self.put(log, stamp + "opencv clang build\n" + stamp + "private gcc build /secret\n")
        self.put("box/build/results/fleet01/opencv-clang/build.log", "[5/85 0.01] personal/home\n")
        self.assertEqual(self.progress("pc", ["ninja"])["details"], "OpenCV · clang · сборка · 5/85")
        self.put(log, stamp + "completed 15 failures 1\n")
        self.assertEqual(self.progress("pc")["phase"], "error")
        self.put("results/fleet02.log", stamp + "completed 3 failures 0\n")
        self.assertEqual(self.progress("arm")["details"], "Готово и проверено · 3/3 сборок")

    def test_overnight_ninja_paths(self):
        for arch, base in (("arm", ""), ("x86", "box/build/")):
            p = base + "qtnight/base/results/real-clang-build"
            self.put(p + ".log", "[103/15432 50.53] Building other/project.o\n")
            self.put(p + ".time", "\tExit status: 0\n", self.base)
            (self.lab / (p + ".time")).symlink_to(self.base / (p + ".time"))
            data = self.progress(arch, ["clang++-19"])
            self.assertEqual(data["details"], "Qt · clang · 103/15432 шагов")
            self.assertIsNone(data["objects"])
            self.assertEqual(data["phase"], "benchmark")

    def test_ninja_edges_do_not_leak_project_paths(self):
        log = "box/build/results/qt043/real-igcc-build.log"
        self.put(log, "[1/2 0.11] Re-running CMake\n[31/16076 7.333] Building secret/file.cpp.o\n")
        self.put(log.replace("igcc", "custom"), "[4/6 1.00] other\n")
        data = self.progress("pc", ["cc1plus"])
        self.assertEqual(data["details"], "Qt · igcc · 31/16076 шагов")
        self.assertEqual(data["phase"], "benchmark")
        self.assertEqual(data["item"], "")
        self.put(log.replace(".log", ".time"), "\tExit status: 1\n")
        self.assertEqual(self.progress("pc")["phase"], "error")
        self.put("box/build/results/qt043/ide-gcc-build2.log", "[8/8 1.321] Done\n")
        self.put("box/build/results/qt043/ide-gcc-build2.time", "\tExit status: 0\n")
        data = self.progress("pc")
        self.assertEqual(data["details"], "Qt Creator · gcc · сборка завершена")
        self.assertEqual(self.progress("pc", ["g++"])["phase"], "done")
        self.assertEqual(data["phase"], "done")

    def test_cpu_and_memory(self):
        self.put("stat", "cpu 7 2 8 70 10 2 1 0 50 40\ncpu0 0 0 0 0", probe.PROC)
        self.put("meminfo", "MemTotal: 8192 kB\nMemAvailable: 3072 kB\n"
                 "SwapTotal: 5120 kB\nSwapFree: 2048 kB\n", probe.PROC)
        data, first = probe.snapshot(self.lab, "x86")
        self.assertIsNone(data["cpu"])
        self.assertEqual(first, (100, 80))
        self.assertEqual([data[k] for k in ("ram_total", "ram_used", "swap")], [8, 5, 3])
        self.put("stat", "cpu 9 2 8 72 12 2 1 2 0 0", probe.PROC)
        second = probe.cpu_sample()
        self.assertEqual(probe.cpu_percent(first, second), 50)
        self.assertIsNone(probe.cpu_percent(second, second))
        self.assertIsNone(probe.cpu_percent(second, first))

    def test_temperature(self):
        self.assertIsNone(probe.temperature())
        self.put("class/thermal/thermal_zone0/type", "acpitz\n", probe.SYS)
        self.put("class/thermal/thermal_zone0/temp", "93000\n", probe.SYS)
        self.assertEqual(probe.temperature(), 93.0)
        base = "class/hwmon/hwmon3/"
        self.put(base+"name", "coretemp\n", probe.SYS)
        for n, raw in enumerate(("63000", "71200", "500000", "bad"), 2):
            self.put(base+f"temp{n}_input", raw, probe.SYS)
        self.assertEqual(probe.temperature(), 71.2)

    def test_jobs_private_and_bounded(self):
        native = self.lab/"box/build/native"
        native.mkdir(parents=True)
        for pid, (cwd, name) in enumerate(((native, "clang++-19"), (self.base, "cc1plus"),
                                           (self.lab, "private"), (native, "ninja")), 1):
            d = probe.PROC/str(pid)
            d.mkdir()
            (d/"cwd").symlink_to(cwd)
            (d/"comm").write_text(name+"\n")
        with patch.object(probe, "read", wraps=probe.read) as read:
            self.assertCountEqual(probe.lab_jobs(self.lab, "x86"), ["clang++-19", "ninja"])
            self.assertNotIn(probe.PROC/"2/comm", [x.args[0] for x in read.call_args_list])
        with patch.object(probe.os, "getuid", return_value=os.getuid()+1), \
                patch.object(probe, "read") as read:
            self.assertEqual(probe.lab_jobs(self.lab, "x86"), [])
            read.assert_not_called()
        # Simulate a bind-mount spelling. Only a matching directory inode qualifies.
        real = os.readlink
        def readlink(name, *args, **kwargs):
            if str(name).endswith("/cwd"):
                return "/work/native"
            return real(name, *args, **kwargs)
        with patch.object(probe.os, "readlink", side_effect=readlink):
            self.assertCountEqual(probe.lab_jobs(self.lab, "x86"), ["clang++-19", "ninja"])
            self.assertEqual(probe.lab_jobs(self.lab, "arm"), [])
        for pid in range(20, 30):
            f = self.put(f"{pid}/comm", "make", probe.PROC)
            (f.parent/"cwd").symlink_to(native)
        jobs = probe.lab_jobs(self.lab, "x86")
        self.assertEqual(len(jobs), 8)
        self.assertEqual(jobs[0], "clang++-19")

    def test_unreadable_proc(self):
        with patch.object(probe.os, "access", return_value=False), \
                patch.object(probe.os, "scandir") as scan:
            self.assertEqual(probe.lab_jobs(self.lab, "x86"), [])
            scan.assert_not_called()

    def test_separate_rc_tree(self):
        self.put("box/build/native/build/gcc/old.o")
        self.put("box/build/native/optimize.ok")
        self.put("amd-01.log", "Starting optimize\noptimize finished in 900 s\n")
        self.put("box/build/native032/target", "x86_64-linux-gnu\n")
        self.put("rc1-01.log", "Starting instrument\n")
        self.assertEqual(self.progress("pc")["phase"], "instrument")
        self.put("box/build/native032/build/gcc/x.o")
        self.put("box/build/native032/build/gcc/y.o")
        self.put("box/build/native032/optimize.log")
        new = self.progress("pc")
        self.assertEqual((new["phase"], new["objects"]), ("optimize", 2))
        self.put("box/build/project/dist/igcc_0.3.1_amd64.deb")
        self.assertEqual(self.progress("pc")["phase"], "optimize")
        self.put("box/build/candidate/dist/igcc_0.3.2~rc1_amd64.deb")
        self.assertEqual(self.progress("pc")["phase"], "package")

    def test_x86_stages(self):
        self.assertEqual(self.progress()["phase"], "prepare")
        self.put("amd-01.log", "Verified native inputs\nStarting instrument\n")
        self.assertEqual(self.progress()["phase"], "instrument")
        native = "box/build/native/"
        self.put(native+"build/gcc/expr.o")
        self.put(native+"build/gcc/cp/pt.o")
        self.put(native+"build/gcc/subdir/extra.o")
        (self.lab/native/"build/gcc/symlink.o").symlink_to(self.lab/native/"build/gcc/expr.o")
        self.put(native+"build/gcc/text.txt")
        self.put(native+"instrument.log", "clang++-19 -c -o pt.o ../../src/gcc/cp/pt.cc\n"
                 "warning: private /secret/file.cc\n")
        step = self.progress()
        self.assertEqual((step["objects"], step["item"]), (1, "pt.cc"))
        self.assertNotIn("secret", json.dumps(step))
        self.put("amd-01.log", "instrument finished in 234 s\nStarting train\n")
        self.assertEqual(self.progress()["phase"], "train")
        self.put(native+"optimize.log", "compile\n")
        self.assertEqual(self.progress()["phase"], "optimize")
        self.put(native+"optimize.ok")
        self.assertEqual(self.progress()["phase"], "optimize")
        self.assertEqual(self.progress()["objects"], 1)
        self.assertNotEqual(self.progress(jobs=["make"])["phase"], "done")

    def test_wrapper_finished_only_compiler(self):
        self.put("box/build/native/optimize.ok")
        self.put("amd-01.log", "Verified native inputs\nStarting instrument\n"
                 "instrument finished in 5000 s\nStarting train\ntrain finished in 30 s\n"
                 "Starting optimize\noptimize finished in 6000 s\n")
        dist = "box/build/project/dist/"
        package = "igcc_0.3.1_amd64.deb"
        self.put(dist+"igcc_0.3.0_amd64.deb.sha256")
        self.put(dist+"igcc-pilot_0.1.0_all.deb")
        self.put(dist+"igcc_0.3.1_arm64.deb")
        data = self.progress()
        self.assertEqual(data["phase"], "optimize")
        self.assertEqual(data["details"], "GCC собран с профилем")
        self.assertEqual(data["item"], "")
        self.put(dist+package, "partial")
        self.assertEqual(self.progress()["phase"], "package")
        self.put(dist+package+".sha256")
        self.assertEqual(self.progress()["details"], "Сборка пакета")
        self.put(dist+package+".sha256", "f"*64+"  "+package+"\n")
        self.assertEqual(self.progress()["phase"], "package")
        self.assertEqual(self.progress()["details"], "Пакет собран")

    def test_bolt_is_not_a_release(self):
        self.put("r031/bolt/final/cc1")
        self.assertEqual(self.progress("arm")["phase"], "bolt")
        self.put("r031/bolt/final/cc1plus")
        data = self.progress("arm")
        self.assertEqual(data["phase"], "bolt")
        self.assertEqual(data["details"], "Оптимизация BOLT завершена")

    @staticmethod
    def qt_lines():
        return [f"{turn} {step} {mode} 6038.1392 ms 4 obj {{}}\n"
                for turn in range(1, 5) for step in ("clean", "local", "spread", "private")
                for mode in ("gcc", "igcc")]

    def test_pilot_paths(self):
        self.put("box/build/native032/target", "x86_64-linux-gnu\n")
        self.put("box/build/native032/build/gcc/old.o")
        self.put("box/build/native040/target", "x86_64-linux-gnu\n")
        self.put("pilot-01.log", "Starting train\n")
        self.put("box/build/native040/build/gcc/first.o")
        self.put("box/build/native040/build/gcc/second.o")
        self.assertEqual(self.progress("pc")["objects"], 2)
        self.assertEqual(self.progress("pc")["phase"], "train")
        self.put("package040/VERSION", "0.4.0\n")
        self.put("results/v040/qt-direct040.log", "".join(self.qt_lines()[:17]))
        self.assertIn("17/32", self.progress("arm")["details"])

    def test_private_diagnostic_candidate(self):
        for machine, base, target in (("arm", "", "aarch64-linux-gnu"),
                                       ("pc", "box/build/", "x86_64-linux-gnu")):
            with self.subTest(machine=machine):
                self.put(base+"package041/VERSION", "0.4.1~exp1\n")
                self.put(base+"native041/target", "unknown\n")
                self.put(base+"native041/build/gcc/test.o")
                self.put(base+"native041/instrument.log", "")
                self.assertIsNone(self.progress(machine)["objects"])
                self.put(base+"native041/target", target+"\n")
                self.assertEqual(self.progress(machine)["objects"], 1)
                self.assertEqual(self.progress(machine)["phase"], "instrument")
                self.put(base+"native041/bolt/cc1.instrument.log")
                prefix = "results/v041/" if machine == "arm" else "box/build/results/"
                self.put(prefix+"r041-bolt.log", "Optimizing cc1")
                self.assertEqual(self.progress(machine)["phase"], "bolt")
                self.put(prefix+"qt-direct041.log", "".join(self.qt_lines()[:4]))
                self.assertIn("4/32", self.progress(machine)["details"])

    def test_visibility_candidate_requires_target_and_version(self):
        for machine, base, target in (("arm", "", "aarch64-linux-gnu"),
                                      ("pc", "box/build/", "x86_64-linux-gnu")):
            with self.subTest(machine=machine):
                self.put(base+"package041/VERSION", "0.4.1~exp1\n")
                self.put(base+"native041/target", target)
                self.put(base+"native041/build/gcc/test.o")
                self.put(base+"native041/optimize.log")
                self.put(base+"native042/target", target)
                self.put(base+"package042/VERSION", "0.4.1~exp1\n")
                self.put(base+"native042/instrument.log")
                self.put(base+"native042/build/gcc/new.o")
                self.put(base+"native042/build/gcc/new2.o")
                self.assertEqual(self.progress(machine)["objects"], 1)
                self.put(base+"package042/VERSION", "0.4.1~exp2\n")
                self.assertEqual(self.progress(machine)["objects"], 2)
                self.assertEqual(self.progress(machine)["phase"], "instrument")
                prefix = "results/v042/" if machine == "arm" else "box/build/results/"
                self.put(base+"native042/bolt/cc1.instrument.log")
                self.put(prefix+"r042-bolt.log", "Optimizing cc1")
                self.assertEqual(self.progress(machine)["phase"], "bolt")

    def test_rc_and_pilot_counts(self):
        for n, stem in enumerate(("direct032", "large032", "release032", "direct040", "nopl040"), 1):
            self.put("box/build/results/qt-"+stem+".log", "".join(self.qt_lines()[:n]))
            self.assertIn(f"{n}/32", self.progress("pc")["details"])
        self.put("box/build/results/qt-cache031.log", "".join(self.qt_lines()[:10]))
        self.assertNotIn("/32", self.progress("pc")["details"])

    def test_dejagnu_counts(self):
        row = "Finished modules exit 1 {'FAIL': 6}\n"
        self.put("box/build/results/dg032-gcc-core.log",
                 row+row+"Finished compat-g++ exit 0 {'PASS': 546}\nStarting abi\n")
        self.assertEqual(self.progress("pc")["details"], "DejaGNU · gcc · основные · 2/12")
        self.put("box/build/results/dg040-igcc-scopes.log", "Finished lookup exit 0 {'PASS': 1}\n")
        self.assertEqual(self.progress("pc")["details"], "DejaGNU · igcc · C++ · 1/9")

    def test_cache_series_counts_reused_and_fresh_work(self):
        steps = ("clean", "local", "undo", "warm", "idle")
        lines = [f"{turn} {step} {mode} 17.2 ms 1 obj {{}}\n"
                 for turn in range(1, 5) for step in steps for mode in ("gcc", "gcc-cache", "igcc")]
        path = "box/build/results/qt-warm040.log"
        self.put(path, "".join(lines[:42]+lines[38:42]))
        self.assertIn("42/60", self.progress("pc")["details"])
        self.put(path, "".join(lines))
        self.assertIn("60/60", self.progress("pc")["details"])
        self.assertEqual("done", self.progress("pc")["phase"])

    def test_arm_qt_active(self):
        self.put("r031/bolt/final/cc1plus")
        self.put("package031/dist/igcc_0.3.1_arm64.deb.sha256")
        name = "results/v031/qt-direct031"
        lines = self.qt_lines()
        for count in (0, 1, 16, 31, 32):
            self.put(name+".log", "".join(lines[:count]))
            self.put(name+".json", "{}")
            data = self.progress("arm")
            self.assertEqual(data["phase"], "benchmark" if count < 32 else "done")
            self.assertIn(f"{count}/32", data["details"])
            self.assertNotEqual(self.progress("arm", ["cc1plus"])["phase"], "done")

    def test_new_experiment_supersedes_qt(self):
        results = "results/v031/"
        old = self.put(results+"qt-direct031.log", "".join(self.qt_lines()))
        self.put(results+"qt-direct031.json", "{}")
        self.assertIn("32/32", self.progress("arm")["details"])
        active = self.put(results+"screen-memory.log", "ninja syntax [31, 29] wall -4% wins 3 CPU -2%\n")
        self.put(results+"screen-memory.json")
        for situation in ("normal", "late report", "equal timestamps"):
            with self.subTest(situation=situation):
                if situation == "late report":
                    self.put(results+"qt-direct031.json", "{}")
                if situation == "equal timestamps":
                    os.utime(old, ns=(active.stat().st_mtime_ns,)*2)
                for jobs in ([], ["cc1plus"]):
                    data = self.progress("arm", jobs)
                    self.assertEqual(data["phase"], "benchmark")
                    self.assertIn("память", data["details"])
                    self.assertNotIn("Qt", data["details"])
                    self.assertNotIn("/32", data["details"])
        self.put(results+"integration.log", "OK\n")
        self.assertEqual(self.progress("arm")["phase"], "done")
        self.assertEqual(self.progress("arm", ["make"])["phase"], "test")

    def test_no_log_or_link_leak(self):
        outside = self.put("outside/other.log", "clang -c hidden.cc\n", self.base)
        fake = self.lab/"box/build/native/instrument.log"
        fake.parent.mkdir(parents=True)
        fake.symlink_to(outside)
        self.assertEqual(self.progress()["item"], "")
        self.put("box/build/native/optimize.log", "make[2]: *** private failed\n")
        data, _ = probe.snapshot(self.lab, "x86")
        self.assertEqual(data["phase"], "error")
        for word in ("hidden", "private", str(self.base), "\n"):
            self.assertNotIn(word, json.dumps(data))

    def test_empty_qt_log_and_fresh_json(self):
        stem = "results/v031/qt-direct031"
        trial = {"round": 2, "step": "local", "samples": [
            {"mode": "igcc"}, {"mode": "gcc"}, {"mode": "gcc"}, {"mode": "unknown"}]}
        self.put(stem+".log")
        self.put(stem+".json", json.dumps({"trials": [trial]}))
        self.assertIn("2/32", self.progress("arm")["details"])
        self.put(stem+".json", "{")
        self.assertIn("0/32", self.progress("arm")["details"])
        self.put(stem+".log", "Traceback (most recent call last):\n")
        self.assertEqual(self.progress("arm")["phase"], "error")

    def test_stdin_once(self):
        before = list(self.lab.iterdir())
        run = subprocess.run([sys.executable, "-B", "-u", "-", "arm", "--once"], cwd=self.lab,
                             input=Path(probe.__file__).read_bytes(), capture_output=True, check=True)
        self.assertEqual(len(run.stdout.splitlines()), 1)
        value = json.loads(run.stdout)
        self.assertEqual(set(value), {"ts", "machine", "cpu", "ram_total", "ram_used", "swap",
                                     "disk_free", "temp", "jobs", "phase", "objects", "item", "details"})
        self.assertEqual(value["machine"], "arm")
        self.assertEqual(list(self.lab.iterdir()), before)


if __name__ == "__main__":
    unittest.main()
