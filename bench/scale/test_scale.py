#!/usr/bin/env python3
"""Short regressions with synthetic counters and a separate real local C++ smoke build."""
from copy import deepcopy
from hashlib import sha256
import json
import lzma
import os
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import unittest

if __package__:
    from . import check as scale, plan
else:
    import check as scale
    import plan
from run import Project, STEPS, expected_objects, mtimes


def names_digest(names):
    return sha256("\n".join(sorted(names)).encode()).hexdigest()


def example(root):
    """Small synthetic evidence for verifier tests. Never published as measurements."""
    p = Project(root/"source", "scale", 17)
    doc = dict(schema=2, units=17, config="Debug", kind="scale", machine="test", batch=4, jobs=2,
               initial_sha256=p.create(), steps=list(STEPS), linker="mold", rounds=2,
               tools={"package": "synthetic"}, modes={}, trials=[])
    active, clean, order = {}, {}, {}
    rng = random.Random(42)
    for mode in scale.MODES:
        compiler = "ig++" if mode == "igcc" else "g++"
        flags = ["-DCMAKE_CXX_COMPILER=/usr/bin/"+compiler, "-DCMAKE_BUILD_TYPE=Debug",
                 "-DCMAKE_LINKER_TYPE=MOLD", "-DEDIT_BATCH=0", "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON",
                 "-DCMAKE_UNITY_BUILD=OFF", "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON"]
        if mode == "gcc-cache":
            flags += ["-DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/ccache;depend_mode=true"]
        doc["modes"][mode] = dict(compiler="14.2.0", options=flags, overrides={}, compile_commands=17,
                                  configure_ms=5, elf_mold=True)
        active[mode] = {}
    for turn in (1, 2):
        for step in STEPS:
            serial = len(doc["trials"])+1
            sources, hits = p.edit(step, serial)
            names = expected_objects(step, hits, p.n, 0, False)
            case = dict(step=step, revision=serial, round=turn, affected=len(hits), sources=sources,
                        expected=p.expected(), samples=[])
            doc["trials"].append(case)
            if turn == 1:
                order[step] = list(scale.MODES)
                rng.shuffle(order[step])
            else:
                order[step].reverse()
            for mode in order[step]:
                if step in scale.FRESH or not active[mode]:
                    for name in names:
                        active[mode][name] = sha256(f"{mode}:{serial}:{name}".encode()).hexdigest()
                if step == "clean":
                    clean[mode] = active[mode].copy()
                if step == "undo":
                    active[mode] = clean[mode].copy()
                count = len(names) if mode != "gcc" else 0
                direct = count if step in ("undo", "warm") else 0
                counters = dict(cache_miss=count-direct, direct_cache_hit=direct, preprocessed_cache_hit=0)
                case["samples"].append(dict(step=step, round=turn, mode=mode, observed=p.expected(), objects=len(names),
                    objects_sha256=names_digest(names), object_bytes=active[mode].copy(), cache_delta=counters,
                    ms=10, cpu_ms=12, link_ms=None if step == "idle" else 1, max_child_rss_kib=100, cache_kib=0))
    return doc


class Check(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_scale_shape_without_building_it(self):
        p = Project(self.root/"unused", "scale", 9000)
        self.assertEqual((p.n, p.group, len(p.spread)), (8999, 100, 37))
        self.assertEqual(len(expected_objects("warm", (), p.n, 0, False)), 9000)
        self.assertFalse(p.path.exists())

    def test_rollback_then_public_restore(self):
        doc = example(self.root)
        result = scale.analyze(doc)
        self.assertEqual(result["steps"]["warm"]["igcc"]["counters_total"]["direct_cache_hit"], 34)
        self.assertEqual(result["steps"]["public"]["gcc-cache"]["objects"], 16)
        rows = doc["trials"]
        for step in ("local", "undo", "spread", "private", "public", "warm", "idle"):
            damaged = deepcopy(doc)
            case = damaged["trials"][STEPS.index(step)]
            case["samples"][0]["object_bytes"]["main.cpp.o"] = "f"*64
            with self.assertRaises(ValueError, msg=step):
                scale.analyze(damaged)
        warm = rows[STEPS.index("warm")]["samples"][0]
        warm["object_bytes"] = next(r["object_bytes"] for r in rows[0]["samples"] if r["mode"] == warm["mode"])
        with self.assertRaisesRegex(ValueError, "warm"):
            scale.analyze(doc)

    def test_wrong_content_only_on_expected_object(self):
        doc = example(self.root)
        undo = doc["trials"][2]["samples"][0]
        undo["object_bytes"][doc["trials"][2]["sources"][0]+".o"] = "1"*64
        with self.assertRaisesRegex(ValueError, "did not recover"):
            scale.analyze(doc)

    def test_reject_mislabeled_driver_and_counters(self):
        data = example(self.root)
        for field in ("launcher", "counter", "hash"):
            doc = deepcopy(data)
            if field == "launcher":
                doc["modes"]["gcc-cache"]["options"].pop()
            elif field == "counter":
                doc["trials"][3]["samples"][0]["cache_delta"]["cache_miss"] += 1
            else:
                doc["trials"][1]["samples"][0].pop("object_bytes")
            with self.assertRaises(ValueError):
                scale.analyze(doc)

    def test_archive_exact_original_bytes_and_refuse_overwrite(self):
        source, dest = self.root/"case.json", self.root/"case.json.xz"
        raw = (json.dumps(example(self.root), indent=2)+"\n").encode()
        source.write_bytes(raw)
        result = scale.process(source, dest)
        self.assertEqual(lzma.decompress(dest.read_bytes()), raw)
        self.assertEqual(scale.process(dest, expected=sha256(raw).hexdigest()), result)
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            scale.process(dest, expected="0"*64)
        with self.assertRaises(FileExistsError):
            scale.process(source, dest)

    def test_plan_limits_and_amortization(self):
        compile_line = "/usr/bin/ig++ -c -MD -MF a.d a.cpp -o a.o"
        link = ": && /usr/bin/ig++ -fuse-ld=mold @list.rsp -o edit && :"
        self.assertTrue(plan.inspect(compile_line+"\n"+link, 1, "igcc", 1024)[1])
        for bad in (" @other.rsp", ""):
            with self.assertRaises(ValueError):
                plan.inspect(compile_line+bad+"\n"+link, 1, "igcc", 1024 if bad else 8)
        self.assertEqual(scale.break_even(10, 3), 4)
        self.assertEqual(scale.break_even(-1, -1), 0)
        self.assertIsNone(scale.break_even(1, 0))

    @unittest.skipUnless(shutil.which("cmake") and shutil.which("ninja") and shutil.which("c++"),
                         "requires CMake, Ninja and a C++ compiler")
    def test_real_small_cpp_smoke(self):
        # This is an ordinary native build. No synthetic speed or ccache claim.
        p = Project(self.root/"small", "scale", 13)
        p.create()
        env = dict(PATH=os.environ["PATH"], HOME=str(self.root), TMPDIR=str(self.root),
                   LC_ALL="C", CLANG_MODULE_CACHE_PATH=str(self.root/"modules"))
        out = self.root/"build"
        compiler = shutil.which("g++-16") or shutil.which("c++")

        def run(*cmd):
            return subprocess.check_output(cmd, env=env, cwd=self.root, text=True, stderr=subprocess.STDOUT)

        run("cmake", "-G", "Ninja", "-S", p.path, "-B", out, "-DCMAKE_BUILD_TYPE=Debug",
            "-DCMAKE_CXX_COMPILER="+compiler, "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON",
            "-DCMAKE_UNITY_BUILD=OFF", "-DEDIT_BATCH=0")
        doc = dict(units=13, trials=[])
        for serial, step in enumerate(STEPS, 1):
            _, hits = p.edit(step, serial)
            if step in ("clean", "warm"):
                run("ninja", "-C", out, "-t", "clean")
            before = mtimes(out)
            run("ninja", "-C", out, "-j2", "edit")
            touched = {name for name, stamp in mtimes(out).items() if before.get(name) != stamp}
            self.assertEqual(touched, expected_objects(step, hits, p.n, 0, False))
            self.assertEqual(int(run(out/"edit")), p.expected())
            hashes = {f.name: sha256(f.read_bytes()).hexdigest() for f in (out/"CMakeFiles/edit.dir").glob("*.o")}
            row = dict(mode="native", object_bytes=hashes, objects=len(touched), objects_sha256=names_digest(touched),
                       cache_kib=0, cache_delta=dict.fromkeys(scale.COUNTERS, 0))
            doc["trials"].append(dict(step=step, round=1, samples=[row]))
        scale.check_objects(doc)


if __name__ == "__main__":
    unittest.main()
