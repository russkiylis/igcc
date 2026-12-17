#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import copy
import io
import json
import lzma
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import report
import run
import table


class FleetTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_totals_preserve_driver_order_and_never_average_machines(self):
        rows = [dict(machine=h, project=p, same_clang_set=True, jobs=4,
                     trials={d: {"seconds": value * factor}
                             for d, value in (("igcc", 2), ("clang", 3), ("gcc", 1))})
                for factor, h in enumerate(table.HOSTS, 1) for p in table.PROJECTS]
        self.assertEqual([g[2] for g in table.totals(rows[::-1])],
                         [[5, 10, 15], [10, 20, 30], [15, 30, 45]])
        self.assertFalse(table.totals(rows[:-1]))
        self.assertFalse(table.totals(rows[:-1] + [rows[0]]))
        for change in (dict(same_clang_set=False), dict(jobs=8)):
            self.assertFalse(table.totals([{**rows[0], **change}] + rows[1:]))

    def test_order_balances_compilers(self):
        names = list(run.TOOLS)
        orders = [run.order(names, off) for off in range(3)]
        for column in zip(*orders):
            self.assertCountEqual(column, names)

    def test_source_pinned_and_filtered(self):
        bundle = self.root / "p.tar.gz"
        dest = self.root / "dest"
        dest.mkdir()
        with tarfile.open(bundle, "w:gz", pax_headers={"comment": "test"}) as t:
            directory = tarfile.TarInfo("project")
            directory.type = tarfile.DIRTYPE
            t.addfile(directory)
            t.addfile(tarfile.TarInfo("../outside"), io.BytesIO())
        spec = dict(archive=bundle.name, commit="test", top="project", sha256="bad")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            run.source(spec, self.root, dest)
        spec["sha256"] = run.digest(bundle)
        with self.assertRaises(tarfile.FilterError):
            run.source(spec, self.root, dest)
        self.assertFalse((self.root / "outside").exists())

    def test_unrelated_files_survive_failure(self):
        keep = self.root / "trial-keep"
        keep.mkdir()
        (keep / "sentinel").write_bytes(b"keep")
        with patch.object(run, "MIN_FREE", 0), patch("builtins.print"):
            row = run.trial("onetbb", "gcc", self.root, self.root/"sample", 4)
        self.assertEqual(row["state"], "failed")
        self.assertTrue(row["temp_removed"])
        self.assertEqual((keep / "sentinel").read_bytes(), b"keep")

    def test_gnu_plan_checks_driver_and_flags(self):
        c = dict(output="a.o", command="/usr/bin/g++ -c a.cpp")
        path = self.root / "compile_commands.json"
        env = run.environment("gcc", 2, self.root, self.root/"source")
        for cmd in ("/usr/bin/clang++-19 -c a.cpp", "/usr/bin/g++ -include cmake_pch.h -c a.cpp"):
            path.write_text(json.dumps([{**c, "command":cmd}]))
            with self.assertRaises(ValueError):
                run.cmake_plan(self.root, env)

    def test_recorded_result_rejects_alterations(self):
        data = report.ROOT / "x86/onetbb.json.xz"
        row = json.loads(lzma.decompress(data.read_bytes()))
        self.assertEqual(report.score(row, "onetbb", "x86")["identical"], 40)
        for name in ("build.time", "check.log", "objects.json", "configure.log"):
            bad = copy.deepcopy(row)
            bad["trials"]["gcc"][name] += " "
            with self.assertRaises(ValueError):
                report.score(bad, "onetbb", "x86")
        for key, value in (("jobs", 10), ("temp_removed", False), ("state", "failed")):
            bad = copy.deepcopy(row)
            payload = json.loads(bad["trials"]["igcc"]["result.json"])
            payload[key] = value
            bad["trials"]["igcc"]["result.json"] = json.dumps(payload)
            with self.assertRaises(ValueError):
                report.score(bad, "onetbb", "x86")

    def test_no_cross_machine_or_partial_triples(self):
        row = json.loads(lzma.decompress((report.ROOT / "x86/onetbb.json.xz").read_bytes()))
        with self.assertRaises(ValueError):
            report.score(row, "onetbb", "arm")
        del row["trials"]["clang"]
        with self.assertRaises(ValueError):
            report.score(row, "onetbb", "x86")


if __name__ == "__main__":
    unittest.main()
