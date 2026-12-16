#!/usr/bin/env python3
"""Offline tests. All trace lines below are synthetic, including paths and PIDs."""
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
from build import verify
from count import parse, KEYS, PREFIX
from measure import frontend_directory, includes, trace_frontend, trace_stats
import verify_data as vd


class OnceReports(unittest.TestCase):
    def read(self, key):
        return vd.load(vd.DATA/"amd64"/(key+".json"))

    def setUp(self):
        self.refs = dict(plot=self.read("includes"), channel=self.read("channel"))
        self.ids = vd.once_builds(self.read("meter-verified"), self.read("once-verified"))

    def test_recorded_totals(self):
        result = vd.once_total(self.read("once-total"), self.refs, self.ids)
        self.assertAlmostEqual(result["once"][0], 1.0088279, places=6)
        self.assertEqual(result["once"][1], 0)
        self.assertEqual(result["same"][1], 13)
        speed = self.read("once-speed")
        self.assertEqual(vd.timing(speed["cases"]["channel"]["timing"])["faster_pairs"], 12)

    def test_bad_hashes_and_headers(self):
        meter, once = self.read("meter-verified"), self.read("once-verified")
        meter["inputs"]["compiler.profdata"] = "1"*64
        with self.assertRaisesRegex(ValueError, "profile"):
            vd.once_builds(meter, once)
        counts, speed, aa = self.read("counts"), self.read("once-speed"), self.read("once-aa")
        counts["cases"]["plot"]["tree"]["max_depth"] += 1
        with self.assertRaisesRegex(ValueError, "different -H"):
            vd.once_cases(counts, speed, aa, self.refs, self.ids)
        speed["frontends"]["variant"] = self.ids[1]
        with self.assertRaisesRegex(ValueError, "preprocessor setup"):
            vd.once_cases(self.read("counts"), speed, aa, self.refs, self.ids)

    def test_bad_samples(self):
        trial = self.read("once-speed")["cases"]["channel"]["timing"]
        trial["wall_ns"]["variant_median"] += 1
        with self.assertRaisesRegex(ValueError, "timing summary"):
            vd.timing(trial)
        trial["pairs"][0]["order"].reverse()
        with self.assertRaisesRegex(ValueError, "timing order"):
            vd.timing(trial)
        total = self.read("once-total")
        total["units"][0]["outputs"]["stderr"] = vd.EMPTY
        with self.assertRaisesRegex(ValueError, "diagnostics"):
            vd.once_total(total, self.refs, self.ids)
        total = self.read("once-total")
        total["units"][1]["outputs"]["unit.o"] = vd.EMPTY
        with self.assertRaisesRegex(ValueError, "products"):
            vd.once_total(total, self.refs, self.ids)

    def test_only_system_path_accepted(self):
        total = self.read("once-total")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"once-total.json"
            total["env"]["PATH"] = "/home/mock/bin"
            path.write_text(json.dumps(total))
            with self.assertRaisesRegex(ValueError, "system PATH"):
                vd.load(path)
            total["env"]["PATH"] = "/usr/bin:/bin"
            total["units"][0]["source"] = "/home/mock/source"
            path.write_text(json.dumps(total).replace("/", r"\/"))
            with self.assertRaisesRegex(ValueError, "raw path"):
                vd.load(path)


class Trace(unittest.TestCase):
    def test_compiler_path_must_not_add_gcc_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            original, clean = folder/"gcc", folder/"ref"
            original.mkdir()
            clean.mkdir()
            (original/"cc1plus").touch()
            (clean/"cc1plus").symlink_to(original/"cc1plus")
            self.assertEqual(frontend_directory(clean), clean.resolve())
            for name in ("include", "include-fixed"):
                with self.subTest(name=name):
                    (original/name).mkdir()
                    with self.assertRaisesRegex(ValueError, "COMPILER_PATH"):
                        frontend_directory(original)
                    (original/name).rmdir()

    def test_paths(self):
        trace = br'''readlink("/usr", 0x01, 4096) = -1 EINVAL (Invalid argument)
readlinkat(AT_FDCWD, "/usr", 0x02, 4096) = -1 EINVAL (Invalid argument)
readlink("/private-input", "target", 2048) = 6
openat(AT_FDCWD, "/mock/qt5/q.h", O_RDONLY|O_NOCTTY) = 3
open("/mock/qt5/q.h", O_RDONLY) = 3
openat(AT_FDCWD, "out", O_WRONLY|O_CREAT) = 4
openat2(AT_FDCWD, "/mock/x\040file", {flags=O_RDONLY}, 24) = 5
openat(AT_FDCWD, "missing", O_RDONLY) = -1 ENOENT (No such file or directory)
openat(AT_FDCWD, "dir/x", O_RDONLY|O_NOCTTY) = -1 ENOTDIR (Not a directory)
'''
        r = trace_stats(trace.splitlines(), {b"/mock/qt5/q.h", b"/mock/x file"}, [])
        self.assertEqual(r["readlink"]["total"]["calls"], 3)
        self.assertEqual(r["readlink_EINVAL"]["total"]["extra"], 1)
        self.assertEqual(r["readlink_ok"]["total"]["calls"], 1)
        self.assertEqual(r["open_matching_H"]["groups"]["qt"]["extra"], 1)
        self.assertEqual(r["open_matching_H"]["total"]["calls"], 3)
        self.assertEqual(r["open_read"]["total"]["calls"], 5)
        self.assertEqual(r["errors"]["open_read"], {"ENOENT": 1, "ENOTDIR": 1})
        for key in ("/mock", "private-input", "target"):
            self.assertNotIn(key, json.dumps(r))

    def test_no_mixed_processes(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            binary = root/"cc1plus"
            binary.touch()
            lines = f'execve("{binary}", ["cc1plus"], 0x01 /* 4 vars */) = 0\nopen("h", O_RDONLY) = 3\n'
            (root/"trace.1").write_text('execve("/test/g++", [], 0x00) = 0\nopen("x", O_RDONLY) = 4\n')
            (root/"trace.2").write_text(lines)
            data = trace_frontend(root, binary, {b"h"}, [])
            self.assertEqual(data["open_read"]["total"]["calls"], 1)
            (root/"trace.3").write_text(lines)
            with self.assertRaises(ValueError):
                trace_frontend(root, binary, {b"h"}, [])

    def test_truncation_and_pch(self):
        with self.assertRaises(ValueError):
            trace_stats([b'openat(AT_FDCWD, "missing"...'], set(), [])
        text = b'#include "a.h"\n#include_next <a.h>\n#import <b.h>\n'
        log = b'. /qt5/a.h\n.. /qt5/b.h\nMultiple include guards may be useful for:\n/y.h\n'
        r, _ = includes(text, log, [])
        self.assertEqual((r["dI_minus_H"], r["max_depth"], r["H_advice_lines"]), (1, 2, 1))
        with self.assertRaises(ValueError):
            includes(text, b".! a.h.gch\n"+log, [])

    def test_meter(self):
        c = dict.fromkeys(KEYS, 0)
        c["stacked"] = 1
        raw = PREFIX+" ".join(f"{k}={v}" for k, v in c.items()).encode()+b"\n"
        self.assertEqual(parse(b". header\n"+raw), (c, b". header\n"))
        for bad in (raw+raw, raw.replace(b"duplicate=0", b"duplicate=1"), b""):
            with self.assertRaises(ValueError):
                parse(bad)

    def test_replay(self):
        args = ["clang++-19", "-flto=thin", "-fprofile-use=/native/compiler.profdata",
                "-o", "/stage/cc1plus", "../libcpp/libcpp.a", "-fuse-ld=lld-19",
                "-Wl,--threads=1,--thinlto-jobs=1,--thinlto-cache-dir=/stage/cache"]
        roots = [Path(s) for s in ("/stage/cache", "/native", "/stage")]
        verify(args, *roots)
        with self.assertRaises(ValueError):
            verify([s.replace("/stage/cache", "/native/thin-cache") for s in args], *roots)
        with self.assertRaises(ValueError):
            verify([s.replace("/stage/cc1plus", "/native/cc1plus") for s in args], *roots)

    def test_worker_counts(self):
        adapter = runpy.run_path(str(Path(__file__).resolve().parents[1]/"walk/build.py"))
        roots = [Path(s) for s in ("/stage/cache", "/native", "/stage")]
        for jobs in adapter["JOBS"]:
            command = ["clang++-19", "-flto=thin", "-fprofile-use=/native/compiler.profdata",
                       "-o", "/stage/cc1", "../libcpp/libcpp.a", "-fuse-ld=lld-19",
                       "-Wl,--threads=10,--thinlto-jobs=5,--thinlto-cache-dir=/native/thin-cache"]
            adapter["redirect"](command, roots[0], jobs)
            verify(command, *roots, jobs)
            with self.assertRaises(ValueError):
                verify(command, *roots, 2 if jobs == 1 else 1)


if __name__ == "__main__":
    unittest.main()
