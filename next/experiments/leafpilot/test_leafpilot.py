#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Local checks for the native pilot. Set GCC16_SOURCE to check real generators."""
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import generate
import stage
from addon import package, source
from init import generate as startup

HERE = Path(__file__).resolve().parent
GNU = os.environ.get("GCC16_SOURCE")


class Pilot(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()

    def sample(self, marker=b""):
        # Only an ELF identification header. Never launched or packed into a deb.
        path = self.root / "sample"
        path.write_bytes(b"\x7fELF\x02\x01\x01" + bytes(9) + b"\x03\x00\x3e\x00" + marker)
        path.chmod(0o700)
        return path

    def test_header_and_markers(self):
        for marker in stage.FORBIDDEN:
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                stage.digest(self.sample(marker), elf=True)
        path = self.sample()
        path.write_bytes(path.read_bytes()[:18] + b"\xb7\x00")
        with self.assertRaises(ValueError):
            stage.digest(path, elf=True)

    def test_recipe_shape(self):
        for name in stage.UNITS:
            hashes = {side: dict.fromkeys([*stage.sources(name), "cc1plus", "cxx",
                                          "compiler.profdata"], "0" * 64) for side in stage.SIDES}
            self.assertEqual(stage.variant_of(hashes), name)
            hashes["base"]["other.o"] = "0" * 64
            with self.assertRaises(ValueError):
                stage.variant_of(hashes)

    def test_isolated_build_limit(self):
        original = (HERE.parents[1]/"lab/prepare").read_bytes()
        revised = source.pilot_prepare(original)
        self.assertNotEqual(original, revised)
        self.assertEqual(revised.replace(b"[[ $jobs =~ ^([1-9]|1[0-2])$ ]]", b"[[ $jobs == 1 || $jobs == 2 ]]"), original)
        with self.assertRaises(ValueError):
            source.pilot_prepare(revised)
        with self.assertRaises(ValueError):
            source.pilot_prepare(original + b"\n")

    def test_collector_recipe(self):
        pair = {k:dict.fromkeys(stage.sources("defer") + ["cc1plus"], digit*64)
                for k,digit in (("base","1"),("leaf","2"))}
        for k,mode in (("base",b"base\n"), ("leaf",b"trial\n")):
            pair[k]["mode"] = sha256(mode).hexdigest()
            pair[k]["cp-gimplify.cc"] = "3"*64
        stage.check_pair("defer", pair)
        for key in ("cc1plus","mode","ggc-page.o","ggc-common.cc","cp-gimplify.cc"):
            with self.subTest(entry=key), self.assertRaises(ValueError):
                broken = dict(pair)
                broken["leaf"] = pair["leaf"].copy()
                broken["leaf"][key] = "4"*64 if key == "cp-gimplify.cc" else pair["base"][key]
                stage.check_pair("defer",broken)

    def test_installed_control(self):
        import qt
        kit = self.root / "kit"
        args = SimpleNamespace(kit=kit, installed=True)
        images = {"base": {"cc1plus": "local"}, "leaf": {"cc1plus": "candidate"}}
        drivers = {"base": kit / "base/bin/ig++", "leaf": kit / "leaf/bin/ig++"}
        sample = self.sample()
        with patch.object(qt, "verify", return_value=(drivers.copy(), images)), \
             patch.object(qt, "query", return_value=str(sample)), \
             patch.object(qt, "digest", side_effect=[qt.EXP2["cxx"], qt.EXP2["cc1plus"]]):
            selected, original, active = qt.selected(args)
            self.assertEqual(selected, dict(drivers, base=stage.DRIVER))
            self.assertEqual(original, images)
            self.assertEqual(active, dict(images, base=qt.EXP2))
        with patch.object(qt, "verify", return_value=(drivers.copy(), images)), \
             patch.object(qt, "query", return_value=str(sample)), \
             patch.object(qt, "digest", return_value="0"*64), self.assertRaises(ValueError):
            qt.selected(args)

    def test_postlink_provenance(self):
        kit = self.root / "kit"
        profiles = kit / "profiles"
        kit.mkdir(mode=0o700)
        profiles.mkdir(mode=0o700)
        hashes = {}
        for side in stage.SIDES:
            root = kit / side
            root.mkdir(mode=0o700)
            (root / "libexec").mkdir(mode=0o700)
            image = self.sample(side.encode()).rename(root / "libexec/cc1plus")
            pin = stage.digest(image)
            stage.install_driver(root, pin)
            profile = profiles / (side + ".fdata")
            profile.write_bytes(side.encode())
            hashes[side] = dict.fromkeys(stage.sources("combined"), pin)
            hashes[side].update(cc1plus=pin, cxx=pin, pre_bolt=sha256(pin.encode()).hexdigest(),
                                prior="1"*64, bolt="2"*64, fdata=stage.digest(profile),
                                training="per-image")
            hashes[side]["compiler.profdata"] = "3"*64
        (kit / "manifest.json").write_text(json.dumps(hashes))

        def query(driver, flag):
            return {"-print-prog-name=cc1plus": str(driver.parents[1] / "libexec/cc1plus"),
                    "-dumpmachine": "x86_64-linux-gnu", "-dumpfullversion": "16.2.0"}[flag]

        with patch.object(stage, "query", side_effect=query):
            self.assertEqual(stage.verify(kit)[1], hashes)
            (profiles / "base.fdata").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                stage.verify(kit)

    def test_startup_reports(self):
        data = json.loads((HERE / "init/results/mac.json").read_text())
        rows = data["reports"]
        self.assertEqual(len(data["source_sha256"]), 4)
        self.assertEqual(len({r["compiler"] for r in rows.values()}), 1)
        for key, count in (("small2", 4), ("small24-O0", 12), ("small24-O2", 12), ("qt", 4)):
            report = rows[key]
            self.assertTrue(report["diagnostics"])
            self.assertEqual(len(report["rounds"]), count)
            for i, row in enumerate(report["rounds"]):
                modes = ("direct", "exec", "fork", "warm")
                self.assertEqual(list(row), [modes[(i + j) % 4] for j in (0, 1, 3, 2)])
                self.assertTrue(all(len(pair) == 2 and min(pair) > 0 for pair in row.values()))
            for name in ("direct", "exec", "fork"):
                ratio = median(r[name][0] / r["warm"][0] for r in report["rounds"])
                self.assertAlmostEqual(ratio, report["median_wall_over_warm"][name])

    def test_driver_paths(self):
        root = self.root / "moved kit"
        driver, prefix = root / "bin/ig++", root / "libexec"
        driver.parent.mkdir(parents=True)
        prefix.mkdir()
        driver.with_name("g++").symlink_to("ig++")
        frontend = prefix / "cc1plus"
        frontend.touch(mode=0o700)
        for old in (False, True):
            with patch.object(stage, "DRIVER", Path("/usr/bin/printf")):
                text = stage.wrapper("0" * 64, original=old)
            # printf's format argument is fixed. Only the mock receives it.
            driver.write_text(text.replace("exec /usr/bin/printf ", "exec /usr/bin/printf '%s\\n' "))
            driver.chmod(0o700)
            for cmd in (str(driver), str(driver.with_name("g++")), "./bin/ig++", "./bin/g++"):
                env = stage.ENV if old or cmd.startswith(".") else dict(stage.ENV, PATH="/nonexistent")
                result = subprocess.run([cmd, "-O2", "with space.cc", "@flags", ""], env=env,
                                        cwd=root, capture_output=True, text=True, check=True)
                self.assertEqual(result.stdout.splitlines(), ["-B" + str(prefix) + "/", "-O2",
                                                              "with space.cc", "@flags", ""])
                self.assertFalse(result.stderr)
        frontend.unlink()
        self.assertNotEqual(subprocess.run([driver], env=stage.ENV, capture_output=True).returncode, 0)

    def test_addon_layout(self):
        sample = self.sample()
        root = self.root / "pkg"
        old = os.umask(0o022)
        try:
            info = package.payload(root, sample, "structural-test", stage.digest(sample), 7)
        finally:
            os.umask(old)
        self.assertEqual(info["version"], "0.5.1~pilot7")
        self.assertEqual(info["cc1plus"], stage.digest(root / package.FRONTEND))
        self.assertEqual((root / "DEBIAN/md5sums").read_text(), package.md5sums(root))
        self.assertFalse((root / "usr/bin").exists())
        self.assertIn("Depends: " + package.DEPENDS, (root / "DEBIAN/control").read_text())
        expected = {**package.FILES, **package.CONTROL, package.ALIAS: None}
        for name in ("DEBIAN/postinst", "DEBIAN/prerm", "usr/bin"):
            with self.subTest(name=name):
                (root / name).touch()
                with self.assertRaises(ValueError):
                    package.contents(root, expected)
                (root / name).unlink()
        (root / package.ALIAS).unlink()
        (root / package.ALIAS).symlink_to("/usr/bin/g++")
        with self.assertRaises(ValueError):
            package.contents(root, expected)

    def test_unchanged_recipe_flags(self):
        def flags(path):
            return [x.strip() for x in path.read_text().splitlines()
                    if x.strip().startswith(("flags=", "link="))]
        ref = flags(HERE.parent / "frontend.inc")
        self.assertEqual(len(ref), 2)
        for path in ("pair/build", "init/build"):
            self.assertEqual(flags(HERE / path), ref)
        for path in ("build", "pair/build", "init/build"):
            subprocess.run(["bash", "-n", HERE / path], check=True)

    def test_link_and_checksum_object_order(self):
        lines = subprocess.check_output(["make", "-n", "-s", "-f", HERE / "pair/trial.mk",
                                         "CXX_OBJS=a.o cp/name-lookup.o b.o cp/cp-gimplify.o c.o",
                                         "OUT=local", "COMPILER=cxx", "LINKER=link", "igcc-trial"],
                                        env=stage.ENV, cwd=self.root, text=True)
        self.assertEqual(lines.count("a.o local/name-lookup.o b.o local/cp-gimplify.o c.o"), 2)

    def test_source_drift(self):
        source = self.root / "t.cc"
        source.write_text("int x;\n")
        for render in (generate.render, startup.render):
            with self.assertRaises(ValueError):
                render(source)

    @unittest.skipUnless(os.environ.get("EXP2_SOURCE"), "set EXP2_SOURCE for the base archive")
    def test_source_bundle(self):
        source.unpack(Path(os.environ["EXP2_SOURCE"]), self.root)
        source.overlay(self.root)
        self.assertTrue((self.root / "distfiles/gcc-16.2.0.tar.xz").is_file())
        for script in ("rebuild", "exp2-rebuild", "next/lab/prepare"):
            subprocess.run(["bash", "-n", self.root / script], check=True)
        for name in ("stage.py", "bolt.py", "smoke.py", "addon/package.py", "addon/source.py"):
            script = self.root / "next/experiments/leafpilot" / name
            subprocess.run([sys.executable, "-B", script, "--help"], check=True,
                           stdout=subprocess.DEVNULL, cwd=self.root)

    @unittest.skipUnless(GNU, "set GCC16_SOURCE to pristine GCC 16.2")
    def test_gcc_sources(self):
        root = Path(GNU).resolve()
        original = root / generate.UNIT
        for opts in ([], ["--base"], ["--diff"]):
            with TemporaryDirectory(dir=self.root) as temp:
                target = Path(temp) / "old"
                subprocess.run([sys.executable, "-B", HERE.parent / "earlytypes/generate.py",
                                root, target, *opts], check=True)
                self.assertEqual(generate.render(original, "--base" in opts, "--diff" in opts),
                                 target.read_bytes())
        for mode in ("base", "lean", "paired", "audit"):
            with TemporaryDirectory(dir=self.root) as temp:
                folder = Path(temp)
                subprocess.run([sys.executable, "-B", HERE.parent / "foldreuse/generate.py",
                                root, folder / "cp-gimplify.cc"], check=True,
                               env=dict(stage.ENV, IGCC_FOLDREUSE_BUILD_MODE=mode))
                if mode in ("paired", "audit"):
                    with self.assertRaises(ValueError):
                        stage.check_source(root, folder, "cp-gimplify", False)
                else:
                    stage.check_source(root, folder, "cp-gimplify", mode == "base")
        raw = startup.render(root / "gcc/toplev.cc")
        self.assertIn("--igcc-pilot-batch", raw)
        self.assertLess(raw.index("init_ggc_heuristics ();\n\n  if (warm)"),
                        raw.index("decode_cmdline_options_to_array_default_mask (argc"))
        self.assertEqual(sha256(original.read_bytes()).hexdigest(), generate.PRISTINE)


if __name__ == "__main__":
    unittest.main()
