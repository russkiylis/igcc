#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the real staged lab5 scheduler without running a build."""
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import Mock, patch

from pool import VERSION, extend, run as invoke

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/"headers"))
import assemble


class Editors(TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.lib = Path(tmp.name).resolve()/"lib"
        assemble.render(cls.lib)
        sys.path.insert(0, str(cls.lib))
        cls.addClassCleanup(sys.path.remove, str(cls.lib))
        import session, editor, retained, routes
        cls.editor, cls.runtime, cls.retained, cls.routes = editor, session, retained, routes
        assert session.VERSION == VERSION
        assert all(Path(x.__file__).parent == cls.lib for x in (editor, session, retained, routes))

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def fixture(self, extra=2, jobs=2, keep=None):
        Type = extend(self.editor, extra)
        if keep:
            with patch.object(self.editor, "Slots", Type):
                Type, _ = self.retained.extension(self.editor, keep)
        pool = Type(self.root, jobs, self.lib, overlap=True)
        self.addCleanup(pool.close)
        return pool

    def task(self, name):
        return self.routes.Task(self.root, self.root/(name+".cpp"), name+".o",
                                "/usr/bin/ig++", ("-O0",), "single", b"", None)

    def test_clean_then_four_units(self):
        pool = self.fixture()
        pool.begin()
        self.assertEqual(len(pool.all), 2)
        with pool.reserve(self.task("clean")) as slot:
            self.assertIsInstance(slot, self.editor.Direct)
        visits = []
        for letter in "abcdabcd":
            pool.begin()
            t = self.task(letter)
            with pool.reserve(t) as lane:
                self.assertTrue(lane.overlap)
                visits.append((lane.index, lane.owner == t))
                lane.owner = t
        self.assertEqual([v[1] for v in visits], [False]*4+[True]*4)
        self.assertEqual(len({v[0] for v in visits}), 4)
        self.assertEqual(len(pool.all), 4)

    def test_original_budget_on_header_invalidation(self):
        s = self.fixture(8)
        s.begin()
        s.begin()
        with s.reserve(self.task("a")) as first:
            with s.reserve(self.task("b")) as second:
                self.assertTrue(first.overlap)
                self.assertFalse(second.overlap)
                self.assertIsNot(first, second)
        with s.reserve(self.task("c")) as third:
            self.assertEqual(third.reason, "edit limit")
        s.begin()
        self.assertEqual(s.remaining, 2)
        self.assertEqual(len(s.all), 10)

    def test_keep_has_a_separate_directory_and_no_second_pipe(self):
        a = self.task("a")
        s = self.fixture(2, 1, a.path)
        s.begin()
        with s.reserve(a) as held:
            self.assertIs(held, s.saved)
            self.assertFalse(held.overlap)
        s.begin()
        self.assertEqual(len({x.directory for x in [s.saved, *s.all]}), 4)
        with s.reserve(self.task("b")) as other:
            self.assertFalse(other.overlap)
            self.assertEqual(s.remaining, 0)

    def test_refresh_and_eviction(self):
        s = self.fixture(1)
        s.begin()
        saved = []
        for name in "abcd":
            t = self.task(name)
            s.begin()
            with s.reserve(t) as lane:
                if lane.owner:
                    self.assertEqual(lane.owner, self.task("a"))
                    lane.close()
                lane.owner = t
                lane.parent = Mock()
                saved.append(lane.parent)
        self.assertTrue(saved[0].close.called)
        s.close()
        self.assertTrue(all(not x.owner and not x.parent for x in s.all))
        for p in saved:
            p.close.assert_called_once()
        s.begin()
        self.assertEqual(len(s.all), 3)

    def test_bounds_and_passthrough(self):
        for x in (-1, 9, 1.5, True):
            with self.assertRaises(ValueError):
                extend(self.editor, x)
        old = self.editor.Slots
        with patch.object(self.runtime, "main", return_value=12) as cli:
            keep_path = sys.path[:]
            try:
                self.assertEqual(invoke(self.lib, ["2", "build", "-j1", "--guards"]), 12)
                cli.assert_called_once_with(["build", "-j1", "--guards"], edit=True)
            finally:
                sys.path[:] = keep_path
        self.assertIs(self.editor.Slots, old)
        for x in ("-1", "1.5", "9", "08"):
            res = run([sys.executable, "-IB", HERE/"pool.py", x, "build"], capture_output=True)
            self.assertEqual(res.returncode, 2)
            self.assertIn(b"EXTRA", res.stderr)


if __name__ == "__main__":
    main()
