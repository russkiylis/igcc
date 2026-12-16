#!/usr/bin/env python3
"""End-to-end events including binary stderr, parallelism and compiler feedback."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest

TOOL = Path(os.environ.get("IGCC_LOG_BIN", Path(__file__).with_name("igcc-log"))).resolve()


class Logging(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.dir = Path(root.name)
        self.events = self.dir / "events"
        self.env = dict(HOME=str(self.dir), PATH="/usr/bin:/bin", IGCC_LOG_DIR=str(self.events),
                        LC_ALL="C", IGCC_CACHE="0")

    def call(self, *args, **extra):
        return subprocess.run([sys.executable, TOOL, *args], env={**self.env, **extra},
                              cwd=self.dir, capture_output=True, timeout=120)

    def records(self):
        return [json.loads(p.read_text()) for p in sorted(self.events.glob("*.json"))]

    def test_metadata(self):
        r = self.call("/bin/sh", "-c", 'printf hello; printf "secret.c:9:4: error: OOPS" >&2; exit 7',
                      "-DKEY=DO_NOT_STORE", "-O2")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (7, b"hello", b"secret.c:9:4: error: OOPS"))
        event, = self.records()
        for secret in ["secret.c", "DO_NOT_STORE", "OOPS", "hello", str(self.dir)]:
            self.assertNotIn(secret, json.dumps(event))
        self.assertEqual(event["options"], ["-O2"])
        self.assertEqual(event["code"], 7)
        self.assertEqual(self.events.stat().st_mode & 0o777, 0o700)
        self.assertEqual(next(self.events.glob("*.json")).stat().st_mode & 0o777, 0o600)

    def test_success(self):
        self.assertEqual(self.call("/bin/echo", "hi").stdout, b"hi\n")
        self.assertFalse(self.events.exists())
        self.call("/bin/sh", "-c", "echo warn >&2", IGCC_LOG_WARNINGS="1")
        self.assertEqual(self.records()[0]["kind"], "diagnostic")

    def test_long_binary(self):
        data = b"BEGIN" + b"A" * 180000 + bytes([254, 255]) + b"END"
        (self.dir / "data").write_bytes(data)
        r = self.call("/bin/sh", "-c", "cat data >&2; exit 12", IGCC_LOG_DETAIL="1")
        self.assertEqual((r.returncode, r.stderr), (12, data))
        event, = self.records()
        self.assertTrue(event["truncated"])
        self.assertEqual(event["stderr_bytes"], len(data))
        self.assertTrue(event["diagnostics"].startswith("BEGIN"))
        self.assertTrue(event["diagnostics"].endswith("END"))

    def test_parallel(self):
        def one(i):
            cmd = f"echo example.c:{i}:3: error: invalid >&2; exit 1"
            return self.call("/bin/sh", "-c", cmd).returncode
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(list(pool.map(one, range(12))), [1]*12)
        self.assertEqual(len(self.records()), 12)
        (self.events/"broken.json").write_text("{")
        self.assertIn(b"events=12 groups=1 ignored=1", self.call("--summary").stdout)

    def test_signal(self):
        r = self.call("/bin/sh", "-c", "kill -TERM $$")
        self.assertEqual(r.returncode, -signal.SIGTERM)
        self.assertEqual(self.records()[0]["kind"], "signal")

    def test_bad_dir(self):
        self.events.symlink_to(self.dir)
        r = self.call("/bin/sh", "-c", "exit 11")
        self.assertEqual(r.returncode, 11)
        self.assertFalse(self.records())
        self.assertIn(b"could not save", r.stderr)

    @unittest.skipUnless(Path("/usr/bin/igcc").exists(), "requires igcc installed on Debian")
    def test_real_compilers(self):
        for compiler in ("igcc", "ig++"):
            bad = self.dir / ("mistake.c" if compiler == "igcc" else "mistake.cc")
            bad.write_text("int f(void){return hidden_missing;}\n")
            command = ["/usr/bin/" + compiler, "-fsyntax-only", "-DKEY=do_not_save", bad.name]
            ref = subprocess.run(command, cwd=self.dir, env=self.env, capture_output=True)
            result = self.call(*command)
            self.assertEqual((result.returncode, result.stdout, result.stderr),
                             (ref.returncode, ref.stdout, ref.stderr))
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("hidden_missing", json.dumps(self.records()))
        self.assertEqual(len(self.records()), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
