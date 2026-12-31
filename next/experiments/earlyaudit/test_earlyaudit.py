#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from collections import Counter
import json
import os
from pathlib import Path
import unittest

import audit
import diagnostics
import regress
import semantic

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE/"results"/(name+".json")).read_bytes())


class Audit(unittest.TestCase):
    def test_saved_reports(self):
        for name in ("focus","broad","semantic","diagnostics"):
            data = read(name)
            counts = sum((Counter(x) for x in data["by_group"].values()),Counter())
            self.assertEqual(counts,Counter(data["counts"]))
            self.assertEqual(sum(counts[k] for k in ("accepted","rejected","unsupported")),
                             data["cases"])
            self.assertLessEqual(counts["hits"],counts["attempts"])
            self.assertLessEqual(counts["attempts"]+counts["bases"],counts["calls"])
        self.assertEqual(read("broad")["cases"],3817)
        self.assertEqual(read("broad")["counts"]["hits"],60718)

    def test_cases(self):
        for module, name in ((regress,"focus"),(semantic,"semantic")):
            jobs = list(module.jobs())
            data = read(name)
            self.assertEqual(len(set(k for k,_,_ in jobs)),len(jobs))
            self.assertEqual(audit.fingerprint(jobs),data["corpus"])
            self.assertEqual(len(jobs),data["cases"])
            for _,_,flags in jobs:
                self.assertIn(flags[0][5:],regress.DIALECTS)
        groups = read("focus")["by_group"]
        self.assertEqual(groups["recover"]["exercised_errors"],174)
        self.assertEqual(groups["recover"]["fallback_errors"],174)
        self.assertEqual(groups["modules"]["attempts"],0)
        self.assertEqual(groups["modules"]["fallback"],3)
        self.assertEqual(semantic.EXPECTED,160)

    @unittest.skipUnless(os.environ.get("GCC16_SOURCE"), "requires GCC 16.2 testsuite")
    def test_inventory(self):
        jobs = list(audit.select(Path(os.environ["GCC16_SOURCE"])))
        self.assertEqual(audit.fingerprint(jobs),read("broad")["corpus"])
        self.assertEqual({name.split("/")[0] for name,_,_ in jobs}, set(audit.NEW))
        self.assertFalse(set(audit.NEW) & set(audit.OLD))

    def test_witness(self):
        marker = audit.MARKER+b"4 1 2 1 0 3 1 6 1 0 1 0 0 0 0\n"
        diagnostic = b"case.cc:1:1: error: missing\n"
        self.assertEqual(audit.proof(diagnostic+marker)[0],diagnostic)
        for bad in (diagnostic,marker*2,marker.replace(b"1 0 3",b"1 1 3"),
                    marker.replace(b"1 0 0 0 0",b"0 0 0 0 0")):
            with self.assertRaises(ValueError):
                audit.proof(bad)

    def test_recovery_needs_two_sites(self):
        first = b"case.cc:1:2: error: first\n"
        second = b"continued.cc:710:4: error: next\n"
        regress.check("recover/x",(1,first+second),{})
        for diag in (first,second,second+first,first+second.replace(b"error:",b"note:")):
            with self.assertRaises(ValueError):
                regress.check("recover/x",(1,diag),{})
        with self.assertRaises(ValueError):
            regress.check("modules/flat",(0,b""),dict(calls=1,attempts=1))

    def test_diagnostic_matrix(self):
        data = read("diagnostics")
        jobs = list(diagnostics.jobs())
        self.assertEqual(data["corpus"],audit.fingerprint(jobs))
        self.assertEqual(len(jobs),234)
        self.assertEqual(len({name for name, _, _ in jobs}),234)
        self.assertEqual(set(data["by_group"]),set(diagnostics.MODES))
        for entry in data["by_group"].values():
            self.assertEqual(entry["rejected"],39)
            self.assertEqual(entry["exercised_errors"],39)
        for name, _, opts in jobs:
            self.assertIn(opts[0],diagnostics.DIALECTS)
            self.assertEqual(opts[1:],diagnostics.MODES[name.split("/")[0]])

    def test_diagnostic_contract(self):
        location = b"case.cc:1:22: error: missing\ncontinued.cc:710:36: error: next\n"
        patch = b"--- case.cc\n+++ case.cc\n@@ -1,4 +1,4 @@\n"+diagnostics.CHANGE
        for mode, payload in (("patch",patch),("fixits",diagnostics.FIX),("color",b"\x1b[0m")):
            name = mode+"/recover/semicolon-gnu++20"
            diagnostics.check(name,(1,location+payload),{})
            with self.assertRaises(ValueError):
                diagnostics.check(name,(1,location),{})
        mutated = diagnostics.FIX.replace(b"1:23",b"1:22")
        with self.assertRaises(ValueError):
            diagnostics.check("fixits/recover/semicolon-c++98",(1,location+mutated),{})
        with self.assertRaises(ValueError):
            diagnostics.check("limit/recover/x",(1,location+b"-fmax-errors=1"),{})


if __name__ == "__main__":
    unittest.main()
