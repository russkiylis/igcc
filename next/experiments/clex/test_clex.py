#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Test source pins, trial overlays and workload verification without a GCC build."""
from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import generate as gen
from run import SUITE, source
from paired import schedule
from verify_lexer import compare


class Lexer(unittest.TestCase):
    def test_pins(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            pins = {}
            for unit in gen.PINS:
                path = root / unit
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_text(unit)
                pins[unit] = sha256(path.read_bytes()).hexdigest()
            with patch.object(gen, "PINS", pins):
                control = gen.render(root, True)
                self.assertEqual(set(control), {gen.LEXER, gen.PARSER})
                for unit in pins:
                    path = root / unit
                    path.write_text("changed")
                    with self.assertRaisesRegex(ValueError, unit):
                        gen.render(root, True)
                    path.write_text(unit)

    def test_lexer(self):
        text = ("enum cpp_ttype\nc_lex_with_flags (int lex_flags)\n{\n  const cpp_token *tok;\n"
                "  timevar_push (TV_CPP);\n retry:\n  tok = get_token ();\n retry_after_at:\n"
                "  return tok->type;\n}\n")
        out = gen.lexer(text)
        self.assertTrue(out.startswith(text))
        self.assertIn("goto retry_after_at;", out)
        self.assertEqual(out.count("timevar_push (TV_CPP);"), 2)
        self.assertNotIn("backup_tokens", out)
        self.assertIn("!flag_preprocess_only && !g_timer", gen.SELECT)
        self.assertIn("!raw_data_tokens", gen.LOOP)
        self.assertIn("lexer->buffer->space (1)", gen.LOOP)

    @unittest.skipUnless(shutil.which("make"), "requires GNU make")
    def test_private_objects(self):
        here = Path(__file__).resolve().parent
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "Makefile").write_text(
                "CXX_OBJS = cp/parser.o c-family/c-lex.o other.o\nCOMPILER = c++\nLINKER = c++\n")
            args = ["make", "-n", "-f", "Makefile", "-f", here.parent / "specializations/trial.mk",
                    "OUT=private", "UNIT=parser", "igcc-trial"]
            env = dict(os.environ, MAKEFILES=str(here / "lexer.mk"))
            text = subprocess.check_output(args, env=env, cwd=work, text=True)
            for line in text.splitlines():
                if "genchecksum" in line or "-o private/cc1plus " in line:
                    self.assertIn("private/parser.o private/c-lex.o other.o", line)
            self.assertEqual(text.count("private/parser.o private/c-lex.o other.o"), 2)
            self.assertEqual(text.count("-o private/c-lex.o private/c-lex.cc"), 1)

    def test_reports(self):
        name = "names"
        inputs = {name: sha256(source(name).encode()).hexdigest()}
        block, _, order = next(schedule(inputs, 2, 13))
        row = dict(id=block, case=name, order=list(order),
                   times=[[9, 18] if k else [10, 20] for k in order])
        trial = dict(suite=SUITE.name, seed=13, host=["Linux", "x86_64"], image="1" * 64,
                     negative=False, rounds=2, inputs=inputs, products={name: ["2" * 64] * 3},
                     blocks=[row])
        control = deepcopy(trial)
        control["negative"] = True
        control["products"][name][2] = "3" * 64
        self.assertEqual(set(compare(trial, control)), {"ab", "aa"})
        for field in ("image", "seed", "negative", "inputs"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                compare(trial, {**control, field: False})
        control["products"][name][1] = "4" * 64
        with self.assertRaises(ValueError):
            compare(trial, control)

    def test_workloads(self):
        self.assertEqual(source("punct").count(";"), 800000)
        self.assertEqual(source("macro").splitlines().count("EMPTY"), 50000)
        self.assertEqual(source("names").count("extern int x;"), 40000)
        with self.assertRaises(ValueError):
            source("other")


if __name__ == "__main__":
    unittest.main()
