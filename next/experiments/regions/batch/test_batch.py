# SPDX-License-Identifier: GPL-3.0-or-later
"""No compiler, network, Qt tree or historical cache required."""
from collections import Counter
from contextlib import chdir
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import shared
    import study
    import verify_batch as evidence
finally:
    sys.path.pop(0)

HEADER = Path("config.h")
DATA = b"#pragma once\nint n = 311;\n"


def case(main=b"first.cpp", *extras, deps=b"alias.h config.h"):
    names = (b"h" + main, b"hconfig.h", b"halias.h", b"iinc", b"pconfig.h.gch",
             b"hinc/optional.h", b"hinc/shadow.h", b"imissing", *extras)
    return shared.Request(names, b"file.o: " + main + b" " + deps + b"\n")


def check(requests, **options):
    return shared.inspect_all(requests, HEADER, frozen=True, **options)


def original(request):
    return study.direct.inspect(request.names, request.dep, HEADER)


class Replay(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.enterContext(chdir(tmp))
        HEADER.write_bytes(DATA)
        for i, name in enumerate(("first.cpp", "second.cpp")):
            Path(name).write_bytes(b'#include "config.h"\n#include "alias.h"\n' + b"\n"*i)
        Path("inc").mkdir()
        Path("inc/optional.h").write_bytes(b"// query only\n")
        for name in ("a.h", "b.h"):
            Path(name).write_bytes(b"constexpr int feature = 1;\n")
        Path("alias.h").symlink_to("a.h")
        self.a, self.b = case(), case(b"second.cpp")

    def agree(self, *requests):
        expected = tuple(original(r) for r in requests)
        self.assertEqual(check(requests), expected)
        self.assertEqual(check(requests, share=False), expected)
        return expected

    def reject(self, request, exception, message):
        with self.assertRaisesRegex(exception, message):
            original(request)
        for share in (False, True):
            with self.assertRaisesRegex(exception, message):
                check((self.a, request), share=share)

    def test_explicit_freeze_and_fixed_requests(self):
        for frozen in (False, None, 1):
            with self.assertRaises(ValueError):
                shared.inspect_all((self.a,), HEADER, frozen=frozen)
        with self.assertRaises(ValueError):
            check(iter((self.a, self.b)))
        with self.assertRaises(ValueError):
            check(())

    def test_positions_duplicates_and_primary(self):
        reverse = shared.Request(self.a.names[::-1], self.a.dep)
        duplicate = shared.Request(self.a.names + (b"halias.h",), self.a.dep)
        swap = shared.Request(self.a.names, b"file.o: alias.h first.cpp config.h\n")
        a, rev, dup, switched, again = self.agree(self.a, reverse, duplicate, swap, self.a)
        self.assertEqual(a, again)
        self.assertEqual(len({s[1] for s in (a, rev, dup, switched)}), 4)

    def test_counts_without_changing_results(self):
        requests = (self.a, self.b)
        baseline, unit, pooled = Counter(), Counter(), Counter()
        with patch.object(study, "HEADER", HEADER):
            expected = study.count_reference(requests, baseline)
            self.assertEqual(expected, check(requests, share=False, counts=unit))
            self.assertEqual(expected, check(requests, counts=pooled))
        self.assertEqual((baseline["stat"], unit["stat"], pooled["stat"]), (26, 16, 9))
        self.assertEqual((baseline["read"], unit["read"], pooled["read"]), (8, 8, 5))
        self.assertEqual((unit["negative_stat"], pooled["negative_stat"]), (6, 3))
        self.assertEqual(pooled["read"], pooled["fstat"])

    def test_absence_is_rechecked_at_next_call(self):
        old = self.agree(self.a, self.b)
        Path("missing").mkdir()
        observed = self.agree(self.a, self.b)
        self.assertNotEqual(old, observed)
        Path("inc/shadow.h").write_bytes(b"// higher priority match\n")
        self.assertNotEqual(observed, self.agree(self.a, self.b))

    def test_has_include_and_symlink_identity(self):
        old = self.agree(self.a, self.b)
        Path("inc/optional.h").unlink()
        changed = self.agree(self.a, self.b)
        self.assertNotEqual(old, changed)
        Path("alias.h").unlink()
        Path("alias.h").symlink_to("b.h")
        self.assertNotEqual(changed, self.agree(self.a, self.b))

    def test_new_pch_or_kind_conflict(self):
        self.agree(self.a)
        self.reject(case(b"second.cpp", b"palias.h"), ValueError, "PCH")
        self.reject(case(b"second.cpp", b"ialias.h"), ValueError, "not a directory")
        Path("config.h.gch").mkdir()
        self.reject(self.b, ValueError, "PCH")

    def test_a_different_command_cannot_cover_missing_observations(self):
        self.reject(case(b"second.cpp", deps=b"config.h first.cpp"), ValueError, "unobserved")
        self.reject(case(b"second.cpp", deps=b"config.h inc/shadow.h"), FileNotFoundError, "shadow.h")
        blocked = case(b"second.cpp", b"ha.h/x", deps=b"config.h a.h/x")
        self.reject(blocked, NotADirectoryError, "a.h/x")

    def test_alias_and_once_duplicate_with_bom(self):
        self.agree(self.a, case(b"second.cpp", b"ha.h"))
        Path("b.h").write_bytes(b"\xef\xbb\xbf" + DATA)
        self.reject(case(b"second.cpp", b"hb.h"), ValueError, "duplicate selected")

    def test_primary_rules_checked_again_on_shared_file(self):
        Path("a.h").write_bytes(b"auto p = __TIMESTAMP__;\n")
        self.agree(self.a)
        self.reject(case(b"alias.h"), ValueError, "timestamp in primary")

    def test_unsupported_selected_or_external_input(self):
        for bad in (b"\xef\xbb\xbf" + DATA, b"auto p = __TIMESTAMP__;\n"):
            HEADER.write_bytes(bad)
            self.reject(self.a, ValueError, "timestamp or BOM")
        HEADER.write_bytes(DATA)
        Path("a.h").write_bytes(b'#pragma GCC dependency "other"\n')
        self.reject(self.a, ValueError, "additional input")

    def test_identity_drift_during_read(self):
        different = Path("b.h").stat()
        with patch.object(shared.os, "fstat", return_value=different):
            self.reject(self.a, ValueError, "changed during lookup")

    def test_breaking_the_barrier_is_unsafe(self):
        # Deliberately misuse private state. The public API does not expose it.
        stale = shared._Batch(HEADER, None)
        before = stale.inspect(self.a)
        Path("a.h").write_bytes(b"constexpr int feature = 2;\n")
        self.assertEqual(stale.inspect(self.a), before)
        fresh, = self.agree(self.a)
        self.assertNotEqual(fresh, before)

    def test_measurement_aborts_on_divergence(self):
        real = study.inspect_all

        def altered(*args, **kwargs):
            output = real(*args, **kwargs)
            return output if "counts" in kwargs else output[::-1]

        with patch.object(study, "HEADER", HEADER), patch.object(study, "inspect_all", altered):
            with self.assertRaisesRegex(ValueError, "different result"):
                study.measure((self.a, self.b), 6)


class Report(unittest.TestCase):
    def test_order_counts_summary_and_anonymity(self):
        trial = HERE.parent / "results/mac-direct.json"
        data = evidence.load(HERE/"results/mac.json")
        evidence.verify(data, trial)
        for mutation in ("path", "clock", "count", "order", "timing", "pair", "pin"):
            changed = deepcopy(data)
            workload = changed["four"]
            if mutation == "path":
                changed["cwd"] = "/private"
            elif mutation == "clock":
                workload["samples"][0]["ns"]["original"] = True
            elif mutation == "count":
                workload["counts"]["original"]["stat"] += 1
            elif mutation == "order":
                workload["samples"][3]["order"].reverse()
            elif mutation == "timing":
                workload["timing"]["shared_over_unit"] += 1
            elif mutation == "pair":
                workload["samples"].pop()
            else:
                changed["trial_sha256"] = "0" * 64
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                evidence.verify(changed, trial)


if __name__ == "__main__":
    unittest.main()
