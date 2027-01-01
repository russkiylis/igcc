# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

import overlap_setup as setup
from driver import Job


class Startup(TestCase):
    def simulate(self, root, mode):
        p = setup.Parser.__new__(setup.Parser)
        self.p = p
        job = Job(root, root/"settings.cpp", root, [], 1)
        job.asm.write_bytes(b"A")
        p.job = p.inspect = p.trial = job
        p.driver = root/"driver"
        p.pid = 10
        p.diagnostics = lambda:b""
        p.rss = lambda:300
        p.close = Mock()
        self.helper = Mock()
        active, waiting = Event(), Event()

        def receive(tag, count):
            self.assertEqual((tag, count), (b"ready", 3))
            waiting.set()
            self.assertTrue(active.wait(2))
            return 11, 1, 2 if mode == "lost" else 1

        def ready(parent):
            header = dict(tokens=150, hits=20, misses=9, dirs=2, path_bytes=350, parent_kib=100, parse_ns=1)
            if parent is p:
                return header
            self.assertIs(parent, self.helper)
            active.set()
            self.assertTrue(waiting.wait(2))
            if mode == "broken":
                raise ValueError("inspector")
            if mode == "changed":
                header["hits"] += 1
            return header

        p.receive = receive
        with patch.object(setup.session.Parser, "__enter__", return_value=p), \
                patch.object(setup.nested, "ready", ready), patch.object(setup.nested, "request") as request, \
                patch.object(setup.nested, "Parent") as parent:
            parent.return_value.__enter__.return_value = self.helper
            self.assertIs(p.__enter__(), p)
            request.assert_called_once_with(p, p.trial.source)
            self.assertEqual(parent.call_args.args[0].out, root/"inspector")
        self.assertEqual((p.pid, p.tokens, p.asm_offset, p.rss_kib), (11, 1, 1, 300))
        self.assertGreater(p.extra["inspector_overlap_ns"], 0)
        self.assertLessEqual(p.extra["inspector_overlap_ns"], min(p.extra["inspector_ns"], p.setup_ns-1))
        p.close_pair(True)

    def test_start_in_parallel(self):
        with TemporaryDirectory() as tmp:
            self.simulate(Path(tmp).resolve(), None)
            self.helper.close.assert_called_once_with(force=True)
            self.p.close.assert_called_once_with(force=True)

    def test_reject_different_header_or_session(self):
        for mode in ("broken", "changed", "lost"):
            with TemporaryDirectory() as tmp, self.subTest(mode=mode):
                with self.assertRaises(ValueError):
                    self.simulate(Path(tmp).resolve(), mode)
                self.helper.close.assert_called_once_with(force=True)
                self.p.close.assert_called_once_with(force=True)
