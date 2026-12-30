#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline checks for the four reports and the narrow refusal logic."""
from argparse import ArgumentParser
import json
from pathlib import Path
import unittest

import gate
from measure import EDITS, FEATURE, HERE, digest, trial
from strict import INPUT, KEY


def report(name):
    return json.loads((HERE / (name + ".json")).read_bytes())


class Filter(unittest.TestCase):
    def test_modes(self):
        for d in gate.LEVELS:
            self.assertTrue(gate.options([*gate.BASIC, d, "-Werror", "-frandom-seed=features"]))
        for more in ([], ["-g3"], ["-g0", "-g"], ["-ggdb"], ["-g2", "-g3"],
                     ["-g", "-fdebug-cpp"], ["-g", "-fmodules"], ["-g", "-fdump-ada-spec"],
                     ["-g", "-include", "prefix.h"], ["-g", "-DQT_FEATURE_sharedmemory=1"],
                     ["-g", "-Wp,-dD"], ["-g", "-flto"], ["-g", "@flags"]):
            self.assertFalse(gate.options([*gate.BASIC, *more]), more)

    def test_header(self):
        other = gate.switch(INPUT, KEY)
        self.assertEqual(other, INPUT.replace(b" 1", b" -1", 1))
        self.assertEqual(gate.switch(other, KEY), INPUT)
        for key in (b"QT_FEATURE_library", b"QT_FEATURE_zstd", b"QT_FEATURE_"):
            self.assertIsNone(gate.switch(INPUT, key))
        for malformed in (INPUT[:-1], INPUT*2, INPUT.replace(b" 1", b" 01"),
                          INPUT.replace(b" 1", b" +1"), INPUT.replace(b"\n", b"\r\n"),
                          b"#pragma once\n" + INPUT, INPUT + b"#undef X\n",
                          b"\xef\xbb\xbf" + INPUT, INPUT + b"// comment\n"):
            self.assertIsNone(gate.switch(malformed, KEY))


class Records(unittest.TestCase):
    def test_provenance(self):
        base = report("report")
        self.assertEqual(set(base["images"]), {"base", "trace"})
        self.assertNotEqual(base["images"]["base"], base["images"]["trace"])
        for n, script in (("report", "measure.py"), ("witnesses", "witnesses.py"),
                          ("strict", "strict.py"), ("contrast", "contrast.py")):
            record = report(n)
            self.assertEqual(record["format"], 1)
            self.assertNotIn("/", json.dumps(record))
            if n in ("strict", "contrast"):
                self.assertEqual(record["images"], base["images"])
                self.assertEqual(set(record["scripts"]), {script, "gate.py", "measure.py",
                                 "strict.py" if n == "contrast" else "witnesses.py"})
                for filename, sha in record["scripts"].items():
                    self.assertEqual(digest((HERE / filename).read_bytes()), sha)
            else:
                self.assertEqual(digest((HERE / script).read_bytes()), record["script"])

    def test_inventory(self):
        units = report("report")["units"]
        self.assertEqual(set(units), {Path(p).name for p in trial.FILES})
        visible, observed, unseen = set(), set(), set()
        for unit, row in units.items():
            v, o, r = (set(row[k]) for k in ("visible", "observed", "repeated"))
            self.assertTrue(o <= v and r <= v)
            self.assertEqual((len(v), len(o), len(r), len(v-o-r)),
                             (125, 12, 42, 80) if unit == "imagecontainer.cpp" else (69, 8, 0, 61))
            visible.update(v)
            observed.update(o)
            unseen.update(v-o)
        self.assertEqual((len(visible), len(observed), len(unseen)), (125, 12, 117))
        self.assertEqual(observed & unseen, {k.decode().removeprefix("QT_FEATURE_") for k in gate.KEYS})

    def test_selected_edits(self):
        base = report("report")
        self.assertEqual(set(base["edits"]), set(EDITS))
        for key, indices in EDITS.items():
            self.assertEqual(set(base["edits"][key]), {Path(trial.FILES[i]).name for i in indices})
            for unit, row in base["edits"][key].items():
                observed = key in base["units"][unit]["observed"]
                self.assertEqual(row["status"], int(key == "sharedmemory" and observed))
                self.assertEqual(row["diagnostics"], bool(row["status"]))
                self.assertEqual(row["assembly_equal"], not observed)
                self.assertEqual(row["dependencies_equal"], key != "version_tagging")
                self.assertEqual(row["search_equal"], key != "version_tagging")
                self.assertFalse(row["events_equal"])

    def test_unsafe_hits(self):
        rows = report("witnesses")["cases"]
        self.assertEqual(set(rows), {"condition", "pasted", "defined", "unused", "optional",
                                    "redefined", "debug"})
        self.assertTrue(all(r["regions_equal"] and r["dependencies_equal"] for r in rows.values()))
        self.assertEqual({n for n, r in rows.items() if not r["observed"] and not r["equivalent"]},
                         {"optional", "redefined", "debug"})
        self.assertTrue(rows["optional"]["search_changed"])
        self.assertEqual(rows["redefined"]["definitions"], 2)
        self.assertEqual(rows["redefined"]["status"], 1)
        self.assertTrue(rows["redefined"]["diagnostics"] and rows["redefined"]["assembly_equal"])
        self.assertFalse(rows["debug"]["assembly_equal"])
        self.assertTrue(rows["defined"]["equivalent"] and rows["defined"]["observed"])

    def test_strict(self):
        old = report("witnesses")["cases"]
        rows = report("strict")["cases"]
        decisions = dict(unused="candidate", debug="options", condition="observed",
                         defined="observed", pasted="observed", redefined="definition-history",
                         optional="inputs", twice="visit-count", undef="definition-history",
                         action="action")
        decisions.update({"unused-g0": "candidate", "unused-g2": "candidate", "second-edit": "edit"})
        self.assertEqual({n: r["decision"] for n, r in rows.items()}, decisions)
        for name, row in rows.items():
            if name in old:
                for k, value in row.items():
                    if k != "decision":
                        self.assertEqual(old[name][k], value, (name, k))
            if row["decision"] == "candidate":
                self.assertTrue(row["equivalent"] and row["assembly_equal"]
                                and row["dependencies_equal"] and not row["diagnostics"]
                                and row["status"] == 0)

    def test_contrast(self):
        base, contrast = report("report"), report("contrast")
        self.assertEqual(contrast["header"], base["files"]["qtcore-config.h"])
        self.assertEqual(set(contrast["units"]), set(base["units"]))
        keys = {k.decode().removeprefix("QT_FEATURE_") for k in gate.KEYS}
        for unit, row in contrast["units"].items():
            previous = base["units"][unit]
            self.assertEqual(row["source"], previous["source"])
            self.assertEqual(set(row["edits"]), keys)
            image = unit == "imagecontainer.cpp"
            for key, result in row["edits"].items():
                self.assertEqual(key in previous["observed"], image)
                self.assertEqual(key in previous["repeated"], image)
                self.assertEqual(result["decision"], "visit-count" if image else "candidate")
                self.assertEqual(result["definitions"], 2 if image else 1)
                error = image and key in ("sharedmemory", "systemsemaphore")
                same = not image or key == "library"
                self.assertEqual(result["status"], int(error))
                self.assertEqual(result["diagnostics"], error)
                self.assertTrue(result["dependencies_equal"])
                self.assertEqual(result["assembly_equal"], same)
                self.assertEqual(result["equivalent"], same)
                if unit in base["edits"].get(key, {}):
                    for field in ("status", "diagnostics", "assembly_equal", "dependencies_equal"):
                        self.assertEqual(result[field], base["edits"][key][unit][field])


def verify_files(root, creator):
    base = report("report")
    qt = root / "usr/include" / trial.TRIPLE / "qt6"
    names, files = {}, {}
    for path in sorted(qt.glob("Qt*/*.h")):
        if path.is_symlink() or not path.is_file():
            continue
        data = path.read_bytes()
        for key, value in FEATURE.findall(data):
            if key in names:
                raise ValueError("duplicate flag")
            names[key] = path.name
            files[path.name] = digest(data)
    if files != base["files"] or len(names) != 129:
        raise ValueError("configuration inventory")
    for k in gate.KEYS:
        if not gate.switch((qt / "QtCore/qtcore-config.h").read_bytes(), k):
            raise ValueError("unsupported header")
    for path in trial.FILES:
        if digest((creator / path).read_bytes()) != base["units"][Path(path).name]["source"]:
            raise ValueError("unexpected unit")
    print("Verified 129 definitions, 4 configuration files and 4 translation units")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--inputs", type=Path, nargs=2, metavar=("SYSROOT", "CREATOR"))
    args = p.parse_args()
    if args.inputs:
        verify_files(*args.inputs)
    unittest.main(argv=[__file__])
