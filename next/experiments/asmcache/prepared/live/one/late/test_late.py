# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from io import BytesIO
from shutil import which
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import Mock
import sys

# Other suites load helpers from varasm and checkpoint with the same names.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import smoke
import session as s
import counter
import nested


class Checkpoint(TestCase):
    def test_nested_parent_lifetime(self):
        raw = nested.generate(counter.generate(s.c.generate()))
        self.assertIn(b"getppid() == igcc_parser_pid", raw)
        self.assertIn(b"getppid() == inspector", raw)
        self.assertIn(b"if (getpid() == inspector) return;", raw)
        self.assertNotIn(b"if (probe) request();", raw)
        self.assertEqual(raw.count(b"igcc_parser_pid = getpid();"), 2)
        parent = Mock()
        parent.proc.stdin = BytesIO()
        parent.receive.return_value = (0, 100, 1, 0, 0)
        parent.diagnostics.return_value = b""
        nested.request(parent, Path("settings.cpp"))
        nested.Parser.__exit__(parent, None, None, None)
        self.assertEqual(parent.proc.stdin.getvalue(), b"s\x0csettings.cppcq")
        parent.close_pair.assert_called_once_with(False)
        parent.reset_mock()
        nested.Parser.__exit__(parent, ValueError, None, None)
        parent.close_pair.assert_called_once_with(True)
        parent.reset_mock()
        parent.receive.return_value = (1, 100, 1, 0, 0)
        with self.assertRaises(ValueError):
            nested.Parser.__exit__(parent, None, None, None)
        parent.close_pair.assert_called_once_with(True)

    def test_complete_worker_validation(self):
        for base in (s.c.generate(), counter.generate(s.c.generate())):
            raw = s.c.pipeline.instrument(s.generate(base))
            for key in (b"DECL_DECLARED_CONSTEXPR_P", b"DECL_IMMEDIATE_FUNCTION_P",
                        b"DECL_DISREGARD_INLINE_LIMITS", b'lookup_attribute("always_inline"',
                        b"node->former_clone_of", b"foreign_owner[i] = true",
                        b"igcc_late::visit(index_+1)", b"guard partial assembly",
                        b"igcc_open_worker(fresh) && fresh != igcc_late::edited",
                        b"dump_function_to_file(current_function_decl", b"late unfinished request"):
                self.assertEqual(raw.count(key), 1)
            self.assertNotIn(b"edited && !remaining", raw)
            self.assertIn(b"index_ == igcc_selection.size()", raw)
            self.assertLess(raw.index(b"igcc_late::visit(index_+1)"), raw.index(b"dump_function_header("))

    def test_identity_and_copies(self):
        site = s.sem.Input((10, 4, 13), "le_expr", 0, "le_expr")
        facts, lowering = {(4, 13): [site]}, {site.key: [(2, 0, "gt_expr")]}
        def bind(raw):
            return s.bind(facts, lowering, s.claims(raw), {2:(18, 35)}, [(0, 18), (18, 35)])
        self.assertEqual(set(bind(b"10 4 13 1 0 0\nE 1\n")), {(4, 13)})
        for note in (b"1 1 0", b"1 0 1", b"2 0 0", b"0 0 0"):
            self.assertFalse(bind(b"10 4 13 "+note+b"\nE 1\n"))
        for malformed in (b"1 4 13 1 0 0\nE 1\n", b"10 4 13 1 1 2\nE 1\n", b"10 4 13 1 0 0\nE 2\n"):
            with self.assertRaises(ValueError):
                bind(malformed)

    def test_evidence_and_rejections(self):
        before, after = smoke.pair("ordinary")
        edit, = s.sem.edits(before, after)
        key = 42, edit.line, edit.column
        old = s.sem.Input(key, "le_expr", 0, "le_expr")
        new = s.sem.Input(key, "lt_expr", 0, "lt_expr")
        allowed = {key[1:]:(old, (2, 0, "le_expr"))}
        table = s.Catalog(before, allowed, {"le_expr":9, "lt_expr":10}, {2:(20, 45)}, 4, 1, 0, 0)
        chosen = table.select(after, 2)
        request = table.prove(chosen, {key[1:]:[new]})
        self.assertEqual(request, [(*key, 2, 0, 0, 9, 10)])
        with self.assertRaises(ValueError):
            table.select(after, 1)
        with self.assertRaises(ValueError):
            table.prove(chosen, {key[1:]:[new, new]})
        with self.assertRaises(ValueError):
            table.select(after.replace(b"++count", b"--count"), 2)
        backend = b"2 20 45 20 47\ncheckpoint 3 45 47\ndone 4 1\n"
        table.validate(request, b"F 2 20 47\nE 4\n", backend)
        for bad in (b"F 2 20 47\nE 2\n", b"F 3 20 47\nE 4\n", b"F 2 20 45\nE 4\n"):
            with self.assertRaises(ValueError):
                table.validate(request, bad, backend)

    @skipUnless(which("c++"), "C++20 compiler required")
    def test_program_answers(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            for kind in smoke.KINDS:
                for data, expected in zip(smoke.pair(kind), (27, 13), strict=True):
                    source = root/"fixture.cc"
                    source.write_bytes(data)
                    command = ["c++", "-std=gnu++20", "-O0", source, "-o", root/"answer"]
                    run(command, capture_output=True, check=True)
                    answer = run([root/"answer"], capture_output=True)
                    self.assertEqual((answer.returncode, answer.stdout, answer.stderr), (expected, b"", b""))
