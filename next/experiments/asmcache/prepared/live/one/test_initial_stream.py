# SPDX-License-Identifier: GPL-3.0-or-later
"""Private streaming tests. Exercise native as, short reads, refused output and late mutation."""
from pathlib import Path
from shutil import which
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase, skipUnless

import combined
import initial_stream as stream


class InitialStream(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.src, self.dst = self.root/"input.s", self.root/"out.o"
        self.src.write_bytes(b".text\n")
        self.consumed = Event()

    def feed(self, command):
        return stream.session(self.src, self.dst, command, self.root, consumed=self.consumed, timeout=15)

    @skipUnless(which("cc"), "native assembler required")
    def test_native_with_a_growing_file(self):
        with self.feed([which("cc")]) as (done, result):
            self.assertTrue(self.consumed.wait(5))
            with self.src.open("ab") as fp:
                fp.write(b".byte 1\n"*70000)
            compiled = stream.now()
            done.set()
        feed = result.result()
        loaded = stream.now()
        data = self.src.read_bytes()
        metrics = stream.check(feed, data, feed.begin, compiled, loaded, loaded+1)
        self.assertEqual(metrics["stream_bytes"], len(data))
        self.assertGreaterEqual(metrics["early_bytes"], 6)
        other = self.root/"direct.o"
        proc = subprocess.run([which("cc"), "-c", self.src, "-o", other], cwd=self.root,
                              env=stream.ENV, capture_output=True, check=True)
        self.assertEqual((proc.stdout, proc.stderr), (b"", b""))
        self.assertEqual(self.dst.read_bytes(), other.read_bytes())

    def test_inputs_are_not_assumed_append_only(self):
        echo = [sys.executable, "-c", "import sys,pathlib\n"
                "pathlib.Path(sys.argv[-1]).write_bytes(sys.stdin.buffer.read())"]
        with self.feed(echo) as (done, result):
            self.assertTrue(self.consumed.wait(5))
            self.src.write_bytes(b".data\n")
            compiled = stream.now()
            done.set()
        feed = result.result()
        loaded = stream.now()
        with self.assertRaises(ValueError):
            stream.check(feed, self.src.read_bytes(), feed.begin, compiled, loaded, loaded)

    def test_no_preexisting_or_diagnostic_output(self):
        command = [sys.executable, "-c", "import sys,pathlib\nsys.stdin.buffer.read()\n"
                   "pathlib.Path(sys.argv[-1]).write_bytes(b'invalid')\nprint('warning', file=sys.stderr)"]
        with self.assertRaisesRegex(ValueError, "assembler status"):
            with self.feed(command) as (done, result):
                self.assertTrue(self.consumed.wait(5))
                done.set()
        with self.assertRaisesRegex(ValueError, "existing output"):
            with self.feed(command) as (done, result):
                done.set()

    def test_cancellation_and_replacement(self):
        command = [sys.executable, "-c", "import sys\nsys.stdin.buffer.read()"]
        with self.assertRaisesRegex(RuntimeError, "producer failed"):
            with self.feed(command):
                self.assertTrue(self.consumed.wait(5))
                raise RuntimeError("producer failed")
        self.consumed.clear()
        with self.assertRaisesRegex(ValueError, "truncated"):
            with self.feed(command) as (done, result):
                self.assertTrue(self.consumed.wait(5))
                self.src.unlink()
                self.src.write_bytes(b".text\n")
                done.set()
