# SPDX-License-Identifier: GPL-3.0-or-later
"""Multiple sites share one assembly frame only after distinct source and typed checks."""
from dataclasses import replace
from pathlib import Path
from shutil import which
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

import batch
from session import sem


class Batch(TestCase):
    def setUp(self):
        self.a, self.b = batch.pair("batch")
        allowed, typed, spans = {}, {}, {}
        for i, edit in enumerate(batch.edits(self.a, self.b)):
            loc = edit.line, edit.column
            fact = sem.Input((42, *loc), "eq_call", 88, "13.6.key.value"+str(i))
            allowed[loc] = fact, (3, 88, "eq_copy")
            typed[loc] = [replace(fact, code="negated_eq_call")]
            spans[edit.line] = [2, 3]
        self.catalog = batch.catalog(8)(self.a, allowed, {}, {3:(40, 60)}, 6, 8, 0, 0)
        self.typed, self.spans = typed, spans

    def test_eight_typed_sites_one_frame(self):
        selection = self.catalog.select(self.b, 3)
        self.assertEqual(self.catalog.group(self.b, 3, self.spans), ({3:(3,)}, [3]))
        requests = self.catalog.prove(selection, self.typed)
        self.assertEqual(len(requests), 8)
        delta = b"F 3 40 75\nE 6\n"
        marks = b"3 40 60 40 75\n"
        self.catalog.validate(requests, delta, marks)
        for bad in (requests[1:], requests+[requests[0]], requests[:-1]+[requests[0]]):
            with self.assertRaises(ValueError):
                self.catalog.validate(bad, delta, marks)
        for meta, events in ((b"F 3 40 76\nE 6\n", marks), (delta, marks*2), (delta, b"")):
            with self.assertRaises(ValueError):
                self.catalog.validate(requests, meta, events)
        self.typed.popitem()
        with self.assertRaises(ValueError):
            self.catalog.prove(selection, self.typed)

    def test_one_bad_location_is_enough(self):
        first = next(iter(self.catalog.allowed))
        fact, site = self.catalog.allowed[first]
        for value in ((replace(fact, key=(44, *first)), site), (fact, (2, 88, "eq_copy")),
                      (replace(fact, word="13.9.key.value0"), site), (replace(fact, decl=91), site)):
            catalog = replace(self.catalog, allowed={**self.catalog.allowed, first:value})
            with self.assertRaises(ValueError):
                catalog.select(self.b, 3)
        with self.assertRaises(ValueError):
            self.catalog.group(self.b, 3, {**self.spans, first[0]:[2]})
        with self.assertRaises(ValueError):
            self.catalog.select(self.b, 2)
        with self.assertRaises(ValueError):
            self.catalog.select(self.b.replace(b"!=", b"==", 1), 3)

    def test_add_one_separate_loop(self):
        loop = b"    for (int i = 0; i <= limit(); ++i)"
        rows = self.a.splitlines()
        source = b"\n".join(rows+[b""]*(402-len(rows))+[loop])
        versions = dict(A=source, B=source.replace(b"<=", b"<"))
        first = min(self.spans)
        result = batch.versions(versions, first, 8)
        self.assertEqual(len(batch.edits(source, result["C"])), 9)
        spans = {**self.spans, 403:[4, 5]}
        self.assertEqual(batch.check_frames(spans, [3, 5], 8), {3:(3,), 5:(5,)})
        for wrong in ([3], [2, 3], [3, 3], [3, 1], [3, 4, 5]):
            with self.assertRaises(ValueError):
                batch.check_frames(spans, wrong, 8)
        for start, count in ((first-1, 8), (first, 9), (True, 8), (first, 1), (first, 16)):
            with self.assertRaises(ValueError):
                batch.versions(versions, start, count)

    @skipUnless(which("clang++") or which("g++"), "C++20 host compiler")
    def test_fixture_results(self):
        tool = which("clang++") or which("g++")
        with TemporaryDirectory() as tmp:
            target = Path(tmp)/"test"
            for kind in batch.KINDS:
                for i, source in enumerate(batch.pair(kind)):
                    run([tool, "-std=c++20", "-O0", "-x", "c++", "-", "-o", target],
                        input=source, capture_output=True, check=True)
                    self.assertEqual(run([target], capture_output=True).returncode,
                                     27 if not i or kind == "overload" else 13, kind)
