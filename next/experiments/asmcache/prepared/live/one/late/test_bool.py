# SPDX-License-Identifier: GPL-3.0-or-later
from dataclasses import replace
from pathlib import Path
from shutil import which
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

import bool_cases as cases
import bool_catalog as table
import bool_source as source
import session as old
import nested
import counter
import publish


class Equality(TestCase):
    def test_actual_generated_variant(self):
        raw = old.c.generate()
        for extra in (False, True):
            for header, gen in ((False, old.generate), (True, nested.generate)):
                starting = gen(counter.generate(raw) if extra else raw)
                variant = source.extend(starting)
                self.assertNotIn(b"namespace bool_call", starting)
                for mark in (b"bool_call::observe(t)", b"bool_call::lower(s,p,owner)",
                             b"single_imm_use(value, &use, &user)",
                             b"gimple_assign_set_rhs_code(copy, BIT_NOT_EXPR)",
                             b"DECL_OVERLOADED_OPERATOR_IS(f, EQ_EXPR)", b"late unfinished request"):
                    self.assertEqual(variant.count(mark), 1)
                manifest = dict(post_ipa=True, prefix_probe=header, boolean_line=101,
                                overlap=True, baseline={"eh_sites":4} if extra else {})
                self.assertEqual(old.c.pipeline.instrument(variant), publish.plugin(manifest))
                with self.assertRaises(ValueError):
                    source.extend(variant)

    def test_whole_line_grammar(self):
        a = b'    if (key == "value")'
        b = b'    if (key != "value")'
        variants = (a, b'  } else '+a.lstrip()+b' {', b'else '+a.lstrip())
        for before in variants:
            edit, = table.edits(before, before.replace(b"==", b"!="))
            self.assertEqual((edit.kind, edit.column), ("boolean", before.index(b"if")+1))
        for after in (a, b+b"\n", b.replace(b"key", b"other"), b+b' // trailing',
                      b.replace(b"value", b"other"), b.replace(b"!", b">"), b+b" "):
            with self.assertRaises(ValueError):
                table.edits(a, after)
        for bad in (a+b' // note', a+b'\\', a+b'\0', a+b'\r', a.replace(b"key", b"key()"),
                    a.replace(b"key", b"this->key"), a.replace(b"value", b'v" "alue'),
                    a.replace(b'"value"', b'u8"value"'), a.replace(b"value", b"\\x76alue"),
                    a.replace(b"if", b"while"), a.replace(b"if", b"if constexpr")):
            with self.assertRaises(ValueError):
                table.edits(bad, bad.replace(b"==", b"!="))

    def test_typed_proof(self):
        a, b = cases.pair("equal")
        item, = table.edits(a, b)
        loc = item.line, item.column
        key = 42, *loc
        before = old.sem.Input(key, "eq_call", 15, "13.6.key.value")
        after = replace(before, code="negated_eq_call")
        catalog = table.Catalog(a, {loc:(before, (3, 15, "eq_copy"))}, {}, {3:(20, 30)}, 6, 1, 0, 0)
        selected = catalog.select(b, 3)
        self.assertEqual(catalog.prove(selected, {loc:[after]}), [(*key, 3, 15, 15, -1, -2)])
        with self.assertRaises(ValueError):
            catalog.select(b, 2)
        for changed in ([], [after, after], [before], [replace(after, decl=16)],
                        [replace(after, key=(44, *loc))], [replace(after, word="13.6.key.other")],
                        [replace(after, word="13.7.key.value")]):
            with self.assertRaises(ValueError):
                catalog.prove(selected, {loc:changed})
        with self.assertRaises(ValueError):
            catalog.prove(selected, {})

    def test_mixed_edit(self):
        fixture = b'    if (key == "displayName")\n    for (int i = 0; i <= limit(); ++i)'
        old_set = dict(A=fixture, B=fixture.replace(b"<=", b"<"))
        new_set = cases.versions(old_set, 1)
        self.assertEqual([e.kind for e in table.edits(fixture, new_set["C"])], ["boolean", "compare"])
        with self.assertRaises(ValueError):
            cases.versions(old_set, 2)

    @skipUnless(which("clang++") or which("g++"), "C++20 host compiler")
    def test_fixture_output(self):
        tool = which("clang++") or which("g++")
        with TemporaryDirectory() as tmp:
            target = Path(tmp)/"test"
            for kind in cases.KINDS:
                for i, data in enumerate(cases.pair(kind)):
                    build = run([tool, "-std=c++20", "-O0", "-x", "c++", "-", "-o", target],
                                input=data, capture_output=True)
                    self.assertEqual(build.returncode, 0, kind)
                    self.assertEqual(run([target], capture_output=True).returncode,
                                     27 if not i or kind == "overload" else 13, kind)
