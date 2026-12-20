#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests use disposable projects with fake compilers. No igcc installation needed."""
import argparse
from contextlib import redirect_stdout, redirect_stderr
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

spec = spec_from_loader("igcc_pilot", SourceFileLoader("igcc_pilot", str(Path(__file__).with_name("igcc-pilot"))))
pilot = module_from_spec(spec)
spec.loader.exec_module(pilot)

# Real CMake generates compile_commands, the codemodel and Ninja rules. These drivers
# only create tiny marker files. They never run a real compiler or linker.
PROJECT = """cmake_minimum_required(VERSION 3.20)
set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_CXX_COMPILER_FORCED ON)
set(CMAKE_CXX_COMPILER_ID_RUN TRUE)
set(CMAKE_CXX_COMPILER_ID GNU)
set(CMAKE_CXX_COMPILER_VERSION 14.2.0)
project(PrivateProject LANGUAGES CXX)
enable_testing()
add_executable(PrivateTarget private.cpp)
target_precompile_headers(PrivateTarget PRIVATE <vector> <numeric>)
target_compile_options(PrivateTarget PRIVATE -Werror=invalid-pch)
add_test(NAME SpecialTest COMMAND "${CMAKE_COMMAND}" -E true)
"""
TOOL = r'''import os, sys, pathlib
P = pathlib.Path
me = P(sys.argv[0])
name = me.name
argv = sys.argv[1:]
marks = me.parent
if "-dumpfullversion" in argv:
    print("14.2.0")
elif "--version" in argv:
    print(name, "14.2.0 CustomerName")
elif argv[0].startswith("-print-prog-name"):
    print(marks/("candidate" if name[0]=="i" else "stock"))
elif name == "readelf":
    print(" [ 0]   " + P(argv[-1]).read_text())
elif name == "ccache" and "--print-stats" in argv:
    root = P(os.environ["CCACHE_DIR"])
    print("cache_miss", len(list(root.glob("miss-*"))))
    print("direct_cache_hit", len(list(root.glob("hit-*"))))
    print("preprocessed_cache_hit 0")
elif name == "ccache":
    os.execv(argv[1], argv[1:])
else:
    out = P(argv[argv.index("-o")+1])
    if "-c" in argv:
        src = P(argv[argv.index("-c")+1])
        if (marks/"change-source").exists():
            src.write_text("changed during build")
        if name.startswith("i") and (marks/"fail").exists():
            print("Private diagnostic")
            sys.exit(3)
        if "-MF" in argv:
            P(argv[argv.index("-MF")+1]).write_text(str(out)+": "+str(src).replace(" ", "\\ ")+"\n")
        if "CCACHE_DISABLE" not in os.environ:
            store = P(os.environ["CCACHE_DIR"])
            label = "hit" if (marks/"cache-hit").exists() else "miss"
            (store/(label+"-"+str(os.getpid()))).touch()
        out.write_bytes(src.read_bytes())
    else:
        marker = "mold 2.37.1" if "-fuse-ld=mold" in argv and not (marks/"bad-linker").exists() else "ld"
        out.write_text(marker)
'''


class Rules(unittest.TestCase):
    def test_pch(self):
        with tempfile.TemporaryDirectory() as tmp:
            def check(flags):
                pilot.check_command({"command": "g++ -c test.cpp "+flags, "directory": tmp})
            for flags in ("-include-pch x", "-x c-header", "-xc++-header", "-x objective-c++-header",
                          "-o 'output file.PCH'", "-include dir/a.gch/version", "-fpch-preprocess",
                          "-Wp,-include-pch,abc", "-Xclang -emit-pch", "@response", "-include"):
                with self.subTest(flags=flags), self.assertRaises(pilot.PilotError):
                    check(flags)
            check("-include 'my header.h' -Werror=invalid-pch -Wno-pch")
            (Path(tmp)/"my header.h.gch").touch()
            with self.assertRaises(pilot.PilotError):
                check("-include 'my header.h'")
            with self.assertRaises(pilot.PilotError):
                pilot.check_tree(Path(tmp), False)
            with self.assertRaises(pilot.PilotError):
                pilot.snapshot(Path(tmp), [])

    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root/"src"
            src.mkdir()
            unit = src/"main.cpp"
            unit.write_text("int a")
            ignore = src/".git"
            ignore.mkdir()
            excluded = src/"out"
            excluded.mkdir()
            external = root/"external"
            external.write_text("external")
            (src/"link").symlink_to(external)
            before = pilot.snapshot(src, ["out"])
            (ignore/"index").touch()
            (excluded/"out.pch").touch()
            external.write_text("edited outside project")
            self.assertEqual(pilot.snapshot(src, ["out"]), before)
            t = unit.stat().st_mtime_ns
            unit.write_text("int b")
            os.utime(unit, ns=(t, t))
            after = pilot.snapshot(src, ["out"])
            self.assertNotEqual(pilot.revision(before), pilot.revision(after))
            self.assertEqual(pilot.changes(before, after, "auto"), (1, "local"))
            (src/"more.cpp").touch()
            self.assertEqual(pilot.changes(before, pilot.snapshot(src, ["out"]), "auto"), (2, "spread"))
            (src/"more.cpp").unlink()
            (src/"public.hpp").touch()
            self.assertEqual(pilot.changes(after, pilot.snapshot(src, ["out"]), "auto"), (1, "header"))

    def test_arguments(self):
        for value in ("CMAKE_DISABLE_PRECOMPILE_HEADERS:BOOL=OFF", "CMAKE_CXX_COMPILER=c++",
                      "CMAKE_C_COMPILER_LAUNCHER=distcc", "CMAKE_LINKER_TYPE=BFD",
                      "CMAKE_BUILD_TYPE:STRING=Debug", "CMAKE_MAKE_PROGRAM=ninja", "NO_EQUALS"):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                pilot.define(value)
        for value in ("CMAKE_PROJECT_INCLUDE:FILEPATH=/tmp/with spaces.cmake", "MY_DEFS=A=B", "FOO="):
            self.assertEqual(pilot.define(value), value)

    def test_ninja_recompact(self):
        header = b"# ninja log v5\n"
        obj = b"0\t6\t32\tx.o\tx\n"
        duplicate = b"1\t7\t33\tx.o\tx\n"
        new = b"1\t7\t34\ty.obj\ty\n"
        link = b"0\t2\t12\tapp\tz\n"
        pch = b"1\t9\t99\theader.gch\th\n"
        old = header + obj + duplicate
        self.assertEqual(pilot.counts(old, old), (0, 0))
        self.assertEqual(pilot.counts(old, old + duplicate + new + new + pch), (2, 1))
        self.assertEqual(pilot.counts(old, header + link + duplicate + new), (1, 0))
        with self.assertRaises(pilot.PilotError):
            pilot.counts(old, old+b"bad log\n")

    def test_summary_and_private_values(self):
        def event(scenario, gcc, igcc, comparable=True, kind="local"):
            return dict(scenario=scenario, comparable=comparable, kind=kind, gcc=dict(wall_ms=gcc),
                        igcc=dict(wall_ms=igcc))
        rows = [event("clean", 4, 2), event("clean", 20, 3), event("clean", 6, 3),
                event("clean", 90, 1, False), event("new", 5, 3), event("new", 1, 1, kind="public"),
                event("known", 100, 1), event("sync", 40, 1), event("cache_hit", 30, 1)]
        result = pilot.summary(rows)
        self.assertEqual(result["clean"]["pairs"], 3)
        self.assertEqual(result["clean"]["speedup"], 2)
        self.assertEqual(result["new"]["pairs"], 2)
        self.assertEqual(result["new"]["speedup"], 1.5)
        self.assertEqual(result["new"]["by_kind"]["public"]["speedup"], 1.0)
        self.assertEqual(result["new"]["by_kind"]["local"]["speedup"], 1.66667)
        pilot.check_export({"summary": result, "pairs": rows})
        for data in ({"versions": {"/home/private": 0}},
                     {"versions": {"gcc": "14.0 /home/private"}},
                     {"pairs": [dict(gcc=dict(output="PrivateName"))]},
                     {"pairs": [dict(kind="PrivateName")]}):
            with self.subTest(data=data), self.assertRaises(pilot.PilotError):
                pilot.check_export(data)


class Project(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.pilot = self.root/"compare"
        self.src = self.root/"customer source"
        self.src.mkdir()
        self.source = self.src/"private.cpp"
        self.source.write_text("private code")
        (self.src/"CMakeLists.txt").write_text(PROJECT)
        self.bin = self.root/"bin"
        self.bin.mkdir()
        for name in ("cmake", "ctest", "ninja"):
            target = shutil.which(name)
            if not target:
                self.skipTest(name+" required")
            (self.bin/name).symlink_to(target)
        for name in ["g++", "gcc", "igcc", "ig++", "readelf", "ccache", "mold", "ld.mold"]:
            path = self.bin/name
            path.write_text("#!"+sys.executable+"\n"+TOOL)
            path.chmod(0o700)
        for name in ["stock", "candidate"]:
            (self.bin/name).write_text(name)
        metadata = self.bin/"build-info"
        metadata.write_text("igcc 0.4.0\n")
        overrides = patch.multiple(pilot, BIN=self.bin, BUILD_INFO=metadata)
        overrides.start()
        self.addCleanup(overrides.stop)

    def invoke(self, *args, status=0):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            code = pilot.main(list(map(str, args)))
        if code != status:
            failure = output.getvalue()
            for path in self.pilot.rglob("*.log"):
                failure += "\n"+str(path)+"\n"+path.read_text(errors="replace")[-1000:]
            self.fail(f"exit {code} instead of {status}\n"+failure)
        return output.getvalue()

    def shared(self):
        return pilot.load(self.pilot/"share.json")

    def test_basic(self):
        self.invoke("init", self.src, self.pilot, "--linker", "system", "--test", "--no-cache")
        first, = self.shared()["pairs"]
        self.assertEqual(first["scenario"], "clean")
        self.assertEqual(first["gcc"]["objects"], 1)
        self.assertTrue(first["same_commands"])
        self.assertEqual(first["igcc"]["elf_checked"], 1)
        self.assertEqual(first["igcc"]["elf_mold"], 0)
        self.assertEqual(self.shared()["pch"], "disabled")
        for side in pilot.SIDES:
            out = self.pilot/side
            self.assertIn("CMAKE_DISABLE_PRECOMPILE_HEADERS:BOOL=ON", (out/"CMakeCache.txt").read_text())
            self.assertNotIn("cmake_pch", (out/"compile_commands.json").read_text())
            self.assertEqual(first[side]["pch"], 0)
            self.assertEqual(first[side]["unity_units"], 0)
        self.invoke("run", self.pilot)
        self.assertEqual(self.shared()["pairs"][-1]["scenario"], "idle")
        self.source.write_text("new private code")
        self.invoke("run", self.pilot)
        last = self.shared()["pairs"][-1]
        self.assertEqual(last["scenario"], "new")
        self.assertEqual(last["kind"], "local")
        self.assertEqual(last["changed_files"], 1)
        self.assertEqual(last["igcc"]["objects"], 1)
        self.source.write_text("private code")
        self.invoke("run", self.pilot)
        report = self.shared()
        self.assertEqual(report["pairs"][-1]["scenario"], "known")
        self.assertEqual(report["summary"]["new"]["pairs"], 1)
        self.invoke("report", self.pilot)
        self.assertEqual(report, self.shared())

    def test_mold_cache_and_private_settings(self):
        name = "CustomerName"
        secret = "PRIVATE_SETTING"
        module = self.root/"private module.cmake"
        module.write_text('file(WRITE "${CMAKE_BINARY_DIR}/setting.txt" "${PRIVATE_SETTING}")\n')
        with patch.dict(os.environ, {"CCACHE_DIR": str(self.root/name), "IGCC_DISABLE": "1"}):
            self.invoke("init", self.src, self.pilot, "--rounds", "2", "-j2",
                        "--target", "PrivateTarget", "--gcc-cache", "-D", secret+"="+name,
                        "-DCMAKE_PROJECT_INCLUDE="+str(module),
                        "--igcc-define", secret+"=TEST", "--test")
        self.assertFalse((self.root/name).exists())
        self.assertFalse(list(self.pilot.glob("round-*")))
        self.assertEqual((self.pilot/"gcc/setting.txt").read_text(), name)
        self.assertEqual((self.pilot/"igcc/setting.txt").read_text(), "TEST")
        doc = self.shared()
        self.assertNotIn(secret, (self.pilot/"private.json").read_text())
        self.assertEqual([r["first"] for r in doc["pairs"]], ["gcc", "igcc"])
        self.assertTrue(doc["igcc_overrides"] and doc["gcc_cache"] and doc["ctest"])
        self.assertEqual(doc["versions"]["package"], "0.4.0")
        self.assertEqual(doc["summary"]["clean"]["pairs"], 2)
        for row in doc["pairs"]:
            for side in pilot.SIDES:
                self.assertEqual(row[side]["elf_mold"], 1)
                self.assertEqual(row[side]["cache"]["cache_miss"], 1)
        for needle in ("CustomerName", "PrivateTarget", "PrivateProject", "private.cpp", "private code",
                       str(self.root), "--", "sha256", "PRIVATE_SETTING", "SpecialTest", "TEST", module.name,
                       pilot.digest(self.source)):
            self.assertNotIn(needle, json.dumps(doc))
        self.source.write_text("cached source")
        (self.bin/"cache-hit").touch()
        self.invoke("run", self.pilot)
        self.assertEqual(self.shared()["pairs"][-1]["scenario"], "cache_hit")
        self.assertNotIn("new", self.shared()["summary"])
        (self.src/"unused.hpp").write_text("not used")
        self.invoke("run", self.pilot, "--kind", "public")
        self.assertEqual(self.shared()["pairs"][-1]["scenario"], "no_object")
        self.assertEqual(self.shared()["pairs"][-1]["kind"], "public")

    def test_automatic_major_and_mismatch(self):
        work = self.root/"preflight"
        work.mkdir()
        paths = {}
        for d in ("gcc", "g++"):
            paths[d] = self.bin/(d+"-16")
            for path in (paths[d], self.bin/("i"+d)):
                path.write_text((self.bin/d).read_text().replace("14.2.0", "16.2.0"))
                path.chmod(0o700)
        opts = dict(linker="mold", no_cache=True, gcc_cache=False)
        with redirect_stdout(StringIO()):
            pilot.choose_reference(work, opts, None)
        self.assertEqual(opts["linker"], "mold")
        self.assertEqual(pilot.binary("g++", opts), paths["g++"])
        paths["gcc"].write_text(paths["gcc"].read_text().replace("16.2.0", "16.1.0"))
        with self.assertRaisesRegex(pilot.PilotError, "--gcc-bin"):
            pilot.choose_reference(work, opts, None)

    def test_versioned_gcc16(self):
        ref = self.root/"private-compiler"
        ref.mkdir()
        for name in ("gcc", "g++"):
            (self.bin/("i"+name)).write_text((self.bin/("i"+name)).read_text().replace("14.2.0", "16.2.0"))
            path = ref/(name+"-16")
            path.write_text((self.bin/name).read_text().replace("14.2.0", "16.2.0"))
            path.chmod(0o700)
        (ref/"stock").write_text("versioned")
        (self.bin/"build-info").write_text("igcc 0.5.0~exp1\n")
        (self.src/"CMakeLists.txt").write_text(PROJECT.replace("14.2.0", "16.2.0"))
        self.assertIn("--gcc-bin", self.invoke("init", self.src, self.pilot, status=1))
        self.assertFalse(self.pilot.exists())
        self.invoke("init", self.src, self.pilot, "--gcc-bin", ref, "--no-cache")
        info = self.shared()
        self.assertEqual(info["linker"], "system")
        self.assertTrue(info["pairs"][0]["same_commands"])
        self.assertEqual(info["versions"]["package"], "0.5.0~exp1")
        for name in ("gcc", "g++", "igcc", "ig++"):
            self.assertEqual(info["versions"][name], "16.2.0")
        self.assertNotIn("private-compiler", json.dumps(info))
        self.source.write_text("edit")
        self.invoke("run", self.pilot)
        self.assertEqual(self.shared()["pairs"][-1]["scenario"], "new")
        (ref/"stock").write_text("changed")
        self.assertIn("Сменились инструменты", self.invoke("run", self.pilot, status=1))

    def test_missing_mold(self):
        (self.bin/"bad-linker").touch()
        text = self.invoke("init", self.src, self.pilot, status=1)
        self.assertIn("Нет метки mold", text)
        self.assertFalse((self.pilot/"share.json").exists())

    def test_failed_ctest(self):
        (self.src/"CMakeLists.txt").write_text(PROJECT.replace("-E true", "-E false"))
        text = self.invoke("init", self.src, self.pilot, "--test", status=1)
        self.assertIn("ctest.log", text)
        self.assertFalse((self.pilot/"share.json").exists())

    def test_reject_forced_pch(self):
        project = self.src/"CMakeLists.txt"
        project.write_text(PROJECT+"set_property(TARGET PrivateTarget PROPERTY DISABLE_PRECOMPILE_HEADERS OFF)\n")
        self.assertIn("PCH", self.invoke("init", self.src, self.pilot, status=1))
        self.assertFalse((self.pilot/"share.json").exists())

    def test_unity_needs_opt_in(self):
        self.invoke("init", self.src, self.pilot, "--igcc-define", "CMAKE_UNITY_BUILD=ON", status=1)
        self.assertFalse(self.pilot.exists())
        self.invoke("init", self.src, self.pilot, "--allow-unity", "--igcc-define", "CMAKE_UNITY_BUILD=ON")
        first = self.shared()["pairs"][0]
        self.assertEqual(first["gcc"]["unity_units"], 0)
        self.assertEqual(first["igcc"]["unity_units"], 1)
        self.assertTrue(self.shared()["unity_allowed"])
        self.assertTrue(self.shared()["igcc_overrides"])
        self.assertFalse(first["same_commands"])

    def test_external_changes_and_failed_pair(self):
        self.invoke("init", self.src, self.pilot)
        original = self.shared()
        (self.bin/"change-source").touch()
        self.source.write_text("first")
        self.assertIn("Во время сравнения", self.invoke("run", self.pilot, status=1))
        self.assertEqual(self.shared(), original)
        self.assertIn("--sync", self.invoke("run", self.pilot, status=1))
        (self.bin/"change-source").unlink()
        self.invoke("run", self.pilot, "--sync")
        self.assertEqual(self.shared()["pairs"][-1]["scenario"], "sync")
        self.assertNotIn("new", self.shared()["summary"])
        self.source.write_text("second")
        (self.bin/"fail").touch()
        before = self.shared()
        self.assertIn("ninja", self.invoke("run", self.pilot, status=1))
        self.assertEqual(self.shared(), before)
        self.assertNotIn("Private diagnostic", str(before))
        (self.bin/"candidate").write_text("substituted compiler")
        self.assertIn("Сменились инструменты", self.invoke("run", self.pilot, "--sync", status=1))

    def test_path_safety(self):
        self.pilot.mkdir()
        witness = self.pilot/"user.txt"
        witness.write_text("keep")
        self.assertIn("новый каталог", self.invoke("init", self.src, self.pilot, status=1))
        self.assertIn("за пределами", self.invoke("init", self.src, self.src/"out", status=1))
        self.assertFalse((self.src/"out").exists())
        self.invoke("init", self.src, self.root/"first", "--exclude", "..", status=1)
        self.invoke("init", self.src, self.root/"next", "--target", "clean", status=1)
        link = self.root/"symlink"
        link.symlink_to(self.pilot)
        self.invoke("init", self.src, link, status=1)
        self.assertEqual(witness.read_text(), "keep")
        self.assertEqual(list(self.pilot.iterdir()), [witness])


if __name__ == "__main__":
    unittest.main(verbosity=2)
