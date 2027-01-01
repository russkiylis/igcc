#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check compiler composition, build order, selection and profile provenance."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main, skipUnless
from unittest.mock import patch
import lzma
import os
import shutil
import subprocess

import large
import report
import compare
import make_inputs

kit, post = compare.kit, compare.driver
recipe, shared = kit.recipe, kit.shared
ROOT = os.environ.get("PILOT2_GCC_SOURCE")
ELF = b"\x7fELF\x02\x01\x01" + bytes(9) + b"\x02\x00\x3e\x00"


class Unit(TestCase):
    def test_validation_module(self):
        self.assertIs(post.kit, kit)
        self.assertIs(post.shared, shared)
        self.assertEqual(post.kit.recipe.UNITS, ("ira", "df-scan", "ira-costs", "ggc-page", "ggc-common"))

    def test_installed_selection_without_qt_modules(self):
        installed = SimpleNamespace(installed=True)
        for image in (post.EXP2["cc1plus"], "0" * 64):
            with patch.dict("sys.modules", {"qt": None}), \
                 patch.object(shared, "selected", return_value=({}, {}, None)), \
                 patch.object(post, "query", return_value=__file__), \
                 patch.object(post, "digest", side_effect=[post.EXP2["cxx"], image]):
                if image == post.EXP2["cc1plus"]:
                    self.assertEqual(post.select(installed)[2]["base"], post.EXP2)
                else:
                    with self.assertRaisesRegex(ValueError, "original installed"):
                        post.select(installed)

    def test_evidence(self):
        full, check, audit = map(report.read, ("large", "check", "audit"))
        summary = report.validate(full, check, audit)
        self.assertEqual(set(summary), {"settings", "gui", "sum"})
        self.assertEqual(round(summary["sum"]["wall_ns"]["saved_percent"], 3), 4.661)
        self.assertEqual(round(summary["sum"]["cpu_ns"]["saved_percent"], 3), 4.660)
        self.assertEqual(summary["settings"]["wall_ns"]["faster"], 2)
        self.assertEqual(summary["gui"]["wall_ns"]["faster"], 2)
        for mutate in ("timing", "order", "pin", "flags", "diagnostic", "count", "selector", "extra"):
            a, b, c = map(report.read, ("large", "check", "audit"))
            case = a["cases"]["gui"]
            if mutate == "timing":
                case["blocks"][0]["trial"]["wall_ns"] += 1
            elif mutate == "order":
                case["blocks"][1]["order"] = "AB"
            elif mutate == "pin":
                case["input"] = large.SETTINGS
            elif mutate == "flags":
                b["cases"][0]["flags"].append("-O3")
            elif mutate == "diagnostic":
                b["cases"][1]["products"]["diagnostic_bytes"] += 1
            elif mutate == "count":
                c["totals"]["calls"]["matched"] += 1
            elif mutate == "selector":
                a["states"] = "01"
            elif mutate == "extra":
                a["extra"] = "private"
            with self.assertRaises(ValueError, msg=mutate):
                report.validate(a, b, c)

    def test_inputs(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            job = SimpleNamespace(source=root / "ide/a.cpp", cwd=root / "obj",
                                  flags=["-std=c++20", "-fPIC"])
            raw = b'# 0 "' + bytes(root) + b'/ide/a.cpp"\nint i;\n'
            expected = b'# 0 "/source/ide/a.cpp"\nint i;\n'
            pin = sha256(expected).hexdigest()
            success = SimpleNamespace(returncode=0, stderr=b"", stdout=raw)
            with patch.object(make_inputs.p, "run", return_value=success) as run:
                packed = make_inputs.preprocess(job, root, pin)
                self.assertEqual(lzma.decompress(packed), expected)
                run.assert_called_once_with(
                    [make_inputs.p.TOOL, *job.flags, "-E", job.source], job.cwd)
                with self.assertRaises(ValueError):
                    make_inputs.preprocess(job, root, "0" * 64)
                success.stderr = b"warning"
                with self.assertRaises(ValueError):
                    make_inputs.preprocess(job, root, pin)
                success.stderr = b""
                job.flags.append("-fpch-preprocess")
                with self.assertRaises(ValueError):
                    make_inputs.preprocess(job, root, pin)

    def test_markers(self):
        a = b"igcc-stackx-mode=2/2\n"
        b = b"igcc-stackx-mode=1/1\n"
        self.assertEqual(large.strip(a + b"warning", "2", "paired"), (b"warning", None))
        self.assertEqual(large.strip(b, "1", "pairduo"), (b"", None))
        for marker in (a + b, a + a, b, b"", a + b"igcc-costrow-mode=1\n"):
            with self.assertRaises(ValueError):
                large.strip(marker, "2", "paired")
        with self.assertRaises(ValueError):
            large.strip(a, "2", "trio")
        with self.assertRaises(ValueError):
            large.strip(b"", "0", "trio")

    def test_cli_mode_guards(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            def image(name):
                dest = root / name
                dest.mkdir()
                (dest / "mode").write_text(name + "\n")
                (dest / "cc1plus").write_bytes(ELF + name.encode())
                return dest / "cc1plus"
            two, three = image("pairduo"), image("paired")
            base, duo, trio = image("base"), image("duo"), image("trio")
            audit, reduced = image("audit"), image("auditduo")
            for args in ((two, "01", reduced), (three, "02", audit), (three, "012", audit),
                         (base, "01", None, duo), (base, "02", None, trio), (duo, "12", None, trio)):
                images, pins = large.selectors(*args)
                self.assertEqual(pins, large.encode(images))
            for args in ((two, "02", None), (three, "12", reduced), (two, "01", audit),
                         (base, "02", None, duo), (duo, "12", None, base)):
                with self.assertRaises(ValueError):
                    large.selectors(*args)

    @skipUnless(shutil.which("make"), "make required for a dry run")
    def test_archive_order(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for key in ("cp-gimplify", *recipe.UNITS):
                (root / (key + ".cc")).touch()
            front = ["cp/x.o", "cp/cp-gimplify.o", "cp/y.o"]
            args = ["make", "-n", "-f", recipe.HERE.parent / "slots/trial.mk",
                    "slot_units=" + " ".join(recipe.UNITS), "CXX_OBJS=" + " ".join(front),
                    "OUT=" + str(root), "PILOT_TMP=" + str(root),
                    "BACKEND=other.o libbackend.a end.o", "COMPILER=compiler", "LINKER=linker",
                    "igcc-slots"]
            commands = subprocess.check_output(args, cwd=root, text=True).splitlines()
            self.assertEqual(sum(x.startswith("compiler ") for x in commands), 7)
            rebuild, = (x.split() for x in commands if x.startswith("llvm-ar-19 rcs"))
            self.assertEqual(rebuild[3:], [str(root / (u + ".o")) for u in recipe.UNITS])
            for prefix in ("build/genchecksum", "linker"):
                row, = (x.split() for x in commands if x.startswith(prefix))
                self.assertNotIn("cp/cp-gimplify.o", row)
                self.assertEqual(row.count(str(root / "cp-gimplify.o")), 1)
                i = row.index("other.o")
                self.assertEqual(row[i + 1:i + 3], [str(root / "libbackend.a"), "end.o"])


@skipUnless(ROOT, "set PILOT2_GCC_SOURCE to the patched GCC 16.2 source tree")
class Sources(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.work = self.root / "work"
        (self.work / "native").mkdir(parents=True)
        (self.work / "native/compiler.profdata").write_bytes(b"fixture")
        self.src = self.work / "src-igcc"
        self.src.symlink_to(Path(ROOT).resolve(strict=True))
        old = os.umask(0o077)
        self.addCleanup(os.umask, old)

    def folder(self, mode):
        out = self.root / mode
        if out.exists():
            return out
        recipe.write(self.src, out, mode)
        fold = kit.load("stackx_test_fold", recipe.HERE.parents[1] / "foldreuse/generate.py")
        name = self.src / "gcc/cp/cp-gimplify.cc"
        (out / "cp-gimplify.cc").write_bytes(f'#line 1 "{name}"\n'.encode() + fold.generate(self.src, "lean"))
        files = ["mode"]
        for key in ("cp-gimplify", *recipe.UNITS):
            source = (out / (key + ".cc")).read_bytes()
            (out / (key + ".o")).write_bytes(sha256(source).digest())
            files.extend([key + ".cc", key + ".o"])
        (out / "cxx").write_text(f'#!/bin/sh\nexec {shared.DRIVER} -B{out}/ "$@"\n')
        (out / "cc1plus").write_bytes(ELF + mode.encode())
        (out / "cc1plus").chmod(0o500)
        files.extend(["cc1plus", "cxx", str(self.work / "native/compiler.profdata")])
        (out / "binary.sha256").write_text("".join(
            f"{shared.digest(out / f)}  {f}\n" for f in files))
        return out

    def test_sources(self):
        report.verify_sources(self.src)
        baseline = recipe.render(self.src.resolve(), "base")
        for mode, (code, costs) in recipe.MODES.items():
            parts = recipe.render(self.src.resolve(), mode)
            text = "".join(parts.values())
            self.assertEqual(text.count("IGCC_TEST_STACKX"), int(code == "paired"))
            self.assertEqual(text.count("igcc-stackx-mode="), int(code == "paired"))
            for name in ("iramove", "callprefix", "costrow"):
                self.assertNotIn("IGCC_TEST_" + name.upper(), text)
                audited = costs if name == "costrow" else code
                self.assertEqual("igcc-" + name + "-audit" in text, audited == "audit")
            for unit in ("ggc-page", "ggc-common"):
                self.assertEqual(parts[unit], baseline[unit])
            self.assertEqual(parts["ira-costs"] == baseline["ira-costs"], costs == "base")
            if code not in ("base", "trial"):
                with self.assertRaises(ValueError):
                    kit.image(self.work, self.folder(mode))

    def test_pairs(self):
        for left, right in kit.PAIRS:
            a = SimpleNamespace(worktree=self.work, base=self.folder(left), trial=self.folder(right))
            metadata = kit.pair(a)
            self.assertEqual(kit.label(metadata), f"pilot3-stackx-{left}-{right}")
        a = SimpleNamespace(worktree=self.work, base=self.folder("trio"), trial=self.folder("base"))
        with self.assertRaises(ValueError):
            kit.pair(a)
        (a.base / "ira.o").write_bytes(b"other")
        with self.assertRaises(ValueError):
            kit.image(a.worktree, a.base)

    def test_select(self):
        a = SimpleNamespace(work=self.work, base=self.folder("base"), trial=self.folder("trio"),
                            tuned=None)
        with patch.object(shared, "query", side_effect=lambda path, _: str(path.parent / "cc1plus")):
            engines, hashes = compare.select(a)
            self.assertEqual(engines["base"], a.base / "cxx")
            self.assertEqual(hashes["trial"], shared.digest(a.trial / "cc1plus"))
        with self.assertRaises(ValueError):
            compare.select(a, matched=True)
        a.tuned = self.root / "kit"
        a.tuned.mkdir()
        profiles = {side: dict(pre_bolt=hashes[key], training="per-image", cc1plus=side)
                    for key, side in zip(("base", "trial"), post.SIDES, strict=True)}
        selected = ({"base": compare.bench.p.TOOL, "leaf": a.tuned / "ig++"}, profiles, profiles)
        with patch.object(post, "select", return_value=selected) as selector:
            _, active = compare.select(a, matched=True)
            self.assertFalse(selector.call_args.args[0].installed)
            self.assertEqual(active["trial"], "leaf")
            compare.select(a)
            self.assertTrue(selector.call_args.args[0].installed)
            profiles["leaf"]["training"] = "shared"
            with self.assertRaises(ValueError):
                compare.select(a)


class PublishedControl(TestCase):
    def test_only_tuned_and_unmatched(self):
        for tuned, matched in ((None, False), (Path("kit"), True)):
            with self.assertRaises(ValueError):
                compare.select(SimpleNamespace(tuned=tuned), matched=matched, pilot3=Path("ig++"))

    def test_check_identity_before_execution(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            cxx, image = root/"bin/ig++", root/"libexec/cc1plus"
            for file in (cxx, image):
                file.parent.mkdir()
                file.write_bytes(b"different")
            with patch.object(compare.driver, "query") as query:
                with self.assertRaises(ValueError):
                    compare.released_pilot(cxx)
                query.assert_not_called()
                with patch.object(compare.driver, "digest", side_effect=[compare.PILOT3_DRIVER, "wrong"]):
                    with self.assertRaises(ValueError):
                        compare.released_pilot(cxx)
                query.assert_not_called()
                for wrong in (True, False):
                    query.side_effect = [str(image) + ("other" if wrong else ""), "16.2.0"]
                    with patch.object(compare.driver, "digest",
                                      side_effect=[compare.PILOT3_DRIVER, compare.PILOT3]):
                        if wrong:
                            with self.assertRaises(ValueError):
                                compare.released_pilot(cxx)
                        else:
                            self.assertEqual(compare.released_pilot(cxx), cxx)


if __name__ == "__main__":
    main()
