#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the Linux report and optionally run a native Mac Qt functional smoke test."""
from argparse import ArgumentParser
from contextlib import chdir
from copy import deepcopy
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import linked as l

REPORT = SOURCE = None


def sample():
    rows = []
    for index, (value, edit, changed, decisions) in enumerate(l.plans()):
        row = dict(value=value, edit=edit, first=l.SIDES[index % 2])
        for side in l.SIDES:
            units = []
            for i, decision in zip(changed, decisions, strict=True):
                d = decision if side == "candidate" else "fresh"
                units.append(dict(index=i, decision=d, full=int(d in ("fresh", "miss")), ns=2,
                                  wall=3, obj=(value, edit) if not i else i, deps=i))
            total = 3 * len(units)
            row[side] = dict(ns=dict(compile=total, archive=1, link=2, run=4, primary=total + 3),
                             units=units, stdout=l.expected(value, edit).decode().strip(),
                             archive=(value, edit), binary=(value, edit), extracted=sorted(l.MEMBERS),
                             diagnostics=l.digest(b""))
        rows.append(row)
    return rows


class Linked(unittest.TestCase):
    def test_orders(self):
        rows = sample()
        l.validate(rows)
        self.assertEqual([r["base"]["stdout"].split()[0] for r in rows],
                         ["352", "358", "462", "638", "352", "355", "357", "355"])
        self.assertEqual([len(r["base"]["units"]) for r in rows], [4] * 5 + [1] * 3)

    def test_reject(self):
        for key in ("archive", "binary", "stdout", "diagnostics", "extracted"):
            rows = sample()
            rows[3]["candidate"][key] = "changed"
            with self.assertRaises(ValueError, msg=key):
                l.validate(rows)
        rows = sample()
        for index, section, field, changed in ((5, "units", "decision", "skipped"),
                                               (3, "units", "deps", "other"),
                                               (6, "units", "obj", "other"),
                                               (1, "ns", "link", 0),
                                               (2, "ns", "primary", 100)):
            copy = deepcopy(rows)
            target = copy[index]["candidate"][section]
            (target[0] if section == "units" else target)[field] = changed
            with self.assertRaises(ValueError, msg=field):
                l.validate(copy)

    def test_extraction(self):
        records = [f"libfour.a({m})".encode() for m in l.MEMBERS]
        syms = [f"00000000 T QmlDesigner::{m}() const".encode() for m in l.METHODS]
        for a, b in [(records[:-1], syms), (records, syms[:-1]), (records + [b"libfour.a(old.o)"], syms)]:
            with self.assertRaises(ValueError):
                l.extracted(b"\n".join(a), b"\n".join(b))
        self.assertEqual(l.extracted(b"\n".join(records), b"\n".join(syms)), sorted(l.MEMBERS))

    def test_diagnostics(self):
        for body in ('print("warning")', 'import sys\nprint("warning", file=sys.stderr)', "exit(2)"):
            with self.assertRaises(ValueError):
                l.command(os.environ, [sys.executable, "-B", "-c", body])

    def test_report(self):
        if REPORT is None:
            self.skipTest("pass --report NEW_RESULT for the Debian run")
        report = json.loads(REPORT.read_bytes())
        self.assertEqual(report["schema"], 1)
        self.assertEqual(report["main"]["source"], l.digest(l.MAIN))
        self.assertEqual(report["link"], list(l.LINK))
        for name in ("linked.py", "trial.py", "direct.py", "store.py"):
            self.assertEqual(report["scripts"][name], l.digest((l.trial.HERE / name).read_bytes()))
        l.validate(report["rows"])

    def test_mac_qt(self):
        if SOURCE is None:
            self.skipTest("pass --mac-qt QMLCOMM for a native Apple Clang and Qt smoke test")
        self.assertEqual(sys.platform, "darwin")
        def qt(what):
            return shlex.split(subprocess.check_output(["pkg-config", what, "Qt6Gui", "Qt6Core"], text=True))
        flags, libs = qt("--cflags"), qt("--libs")
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "run"
            src = l.trial.prepare(SOURCE.resolve(), root)
            env = dict(os.environ, TMPDIR=tmp, CLANG_MODULE_CACHE_PATH=tmp)
            with chdir(root / "build"):
                compiler = "/usr/bin/clang++"
                opts = [compiler, "-std=gnu++20", "-O0", "-fPIC", *l.SECTIONS, *flags,
                        *("-I../src/" + s for s in ("commands", "container", "interfaces", "types"))]
                Path("main.cc").write_bytes(l.MAIN)
                l.command(env, [*opts, "-c", "main.cc", "-o", "main.o"])
                Path("../src/local_setting.h").write_bytes(l.trial.configuration(311))
                for edit in (0, 3, 5, 3):
                    if edit:
                        (Path("../src") / l.trial.FILES[0]).write_bytes(
                            src.replace(b" + amount;", f" + amount + {edit};".encode()))
                    for i in ((0,) if edit else l.ALL):
                        l.command(env, [*opts, "-DACTIVE_CHANNEL=" + str(int(i == 0)), "-include",
                                        "../src/local_setting.h", "-c", "../src/" + l.trial.FILES[i],
                                        "-o", l.MEMBERS[i]])
                    Path(l.ARCHIVE).unlink(missing_ok=True)
                    l.command(env, [l.AR, "rcs", l.ARCHIVE, *l.MEMBERS])
                    l.command(env, [compiler, "-Wl,-dead_strip", "main.o", l.ARCHIVE, *libs, "-o", "probe"])
                    l.command(env, ["./probe"], l.expected(311, edit))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--mac-qt", type=Path)
    opt, rest = parser.parse_known_args()
    REPORT, SOURCE = opt.report, opt.mac_qt
    unittest.main(argv=[__file__, *rest])
