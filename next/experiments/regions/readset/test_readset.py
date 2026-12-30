# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile a tiny C helper. No GCC tree, Qt installation or network needed."""
from copy import deepcopy
import importlib.util
import os
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import checks
    import verify_readset as evidence
finally:
    sys.path.pop(0)

# Bind the parent's regression tests to our get/put without changing its module.
spec = importlib.util.spec_from_file_location("readset_cases", HERE.parent/"test_direct.py")
cases = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cases)


class Native(cases.Direct):
    @classmethod
    def setUpClass(cls):
        folder = cls.enterClassContext(TemporaryDirectory())
        cls.scan = checks.build(Path(folder))
        cls.check = staticmethod(checks.inspector(cls.scan, frozen=True))
        direct = checks.direct
        cases.direct = SimpleNamespace(**dict(vars(direct), inspect=cls.check,
                                              get=checks.bind(direct.get, cls.check),
                                              put=checks.bind(direct.put, cls.check)))

    def agree(self, dep=cases.DEP):
        args = checks.direct.queries(cases.search_log(*self.rows)), dep, self.header
        result = self.check(*args)
        self.assertEqual(result, checks.direct.inspect(*args))
        return result

    def reject(self, exception, dep=cases.DEP):
        args = checks.direct.queries(cases.search_log(*self.rows)), dep, self.header
        for fn in (self.check, checks.direct.inspect):
            with self.assertRaises(exception):
                fn(*args)

    def test_native_binary_matches_all_boundaries(self):
        patterns = b".incbin", b".include ", b"pragma GCC dependency"
        def compare(data):
            self.assertEqual(self.scan(data, len(data)), int(any(p in data for p in patterns)), data)
        for pattern in patterns:
            for prefix in (b"", b".", b"GG", b"GGGGG\x00", b"p\x00....G", b"\xff"*63):
                for suffix in (b"", b"\x00", b"GGGGGGGG", b" .incbin"):
                    for i in range(len(pattern) + 1):
                        compare(prefix + pattern[:i] + suffix)
                        compare(prefix + pattern[i:] + suffix)
            for pos in range(len(pattern)):
                compare(pattern[:pos] + b"\x00" + pattern[pos+1:])
        rng = Random(123)
        for _ in range(5000):
            pattern = rng.choice(patterns)
            compare(rng.randbytes(rng.randrange(80)) + pattern[:rng.randrange(len(pattern)+1)] +
                    rng.randbytes(rng.randrange(80)))

    def test_new_call_cannot_borrow_dependency(self):
        self.agree()
        self.rows.remove(b"hinc/feature.h")
        self.reject(ValueError)

    def test_noncanonical_dep_and_alias_are_distinct(self):
        alias = Path("alias.h")
        alias.symlink_to(self.feature)
        dep = b"file.o: main.cpp config.h alias.h inc/./feature.h\n"
        self.agree(dep)
        alias.unlink()
        self.reject(FileNotFoundError, dep)
        other = Path("another.h")
        other.write_bytes(self.feature.read_bytes())
        alias.symlink_to(other)
        self.reject(ValueError, dep)

    def test_symlink_parent_is_not_a_lexical_shortcut(self):
        Path("nested/child").mkdir(parents=True)
        Path("link").symlink_to("nested/child")
        Path("feature.h").symlink_to(self.feature)
        self.rows.append(b"hfeature.h")
        self.agree()
        Path("nested/feature.h").write_bytes(self.feature.read_bytes())
        self.reject(ValueError, b"file.o: main.cpp config.h link/../feature.h\n")

    def test_role_positions_and_timestamp(self):
        original = self.agree()
        self.rows.append(b"hinc/./feature.h")
        self.assertNotEqual(self.agree(), original)
        self.feature.write_bytes(b"__TIMESTAMP__")
        self.agree()
        self.reject(ValueError, b"file.o: inc/feature.h main.cpp config.h\n")

    def test_query_only_alias_cannot_hide_duplicate(self):
        self.agree()
        self.optional.write_bytes(cases.BOM + self.header.read_bytes())
        self.reject(ValueError)

    def test_hard_link_to_selected_is_refused(self):
        Path("other.h").hardlink_to(self.header)
        self.reject(ValueError)

    def test_recheck_drift_during_read(self):
        different = self.optional.stat()
        with patch.object(os, "fstat", return_value=different):
            self.reject(ValueError)

    def test_nul_before_unsupported_marker(self):
        for marker in (b".incbin", b".include ", b"pragma GCC dependency"):
            self.optional.write_bytes(b"abc\x00" + marker)
            self.reject(ValueError)

    def test_frozen_is_explicit(self):
        for value in (None, False, 1):
            with self.assertRaises(ValueError):
                checks.inspector(self.scan, frozen=value)


class Reports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = evidence.load(HERE/"results/mac.json")
        cls.parent = evidence.load(HERE.parent/"results/mac-direct.json")

    def test_counts_and_paired_comparison(self):
        verified = evidence.verify(self.report, self.parent)
        self.assertEqual((verified["controls"], verified["traced"]), (15, 7))
        self.assertEqual(verified["new_bodies"]["pairs"], 24)
        self.assertEqual(len(verified["by_step"]), 6)

    def test_forged_archive(self):
        for group, key, value in (
            ("scripts", "scan.c", "0"*64), ("images", "base", "0"*64),
            ("command", "base", "0"*64), ("inputs", evidence.FILES[0], "0"*64),
            ("state", "step", "body5"), ("result", "deps", "0"*64),
            ("result", "output", "0"*64), ("result", "decision", "exact"),
            ("sample", "order", ["readset", "original"]),
            ("state", "samples", []), ("time", "get_ns", True),
            ("time", "put_ns", 0), ("root", "path", "extra"), ("time", "checks", 0),
        ):
            d = deepcopy(self.report)
            state = d["rows"][3]
            sample = state["samples"][0]
            with self.subTest(group=group, key=key):
                targets = dict(scripts=d["scripts"], images=d["images"], root=d,
                               command=d["commands"][evidence.FILES[0]], inputs=d["inputs"],
                               state=state, sample=sample, result=state["results"][0],
                               time=sample["readset"])
                targets[group][key] = value
                with self.assertRaises(ValueError):
                    evidence.verify(d, self.parent)


if __name__ == "__main__":
    unittest.main()
