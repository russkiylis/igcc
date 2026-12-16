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
import time
import unittest

TOOL = Path(os.environ.get("IGCC_LOG_BIN", Path(__file__).with_name("igcc-log"))).resolve()
COMMAND = [str(TOOL)] if TOOL.read_bytes()[:4] == b"\x7fELF" else [sys.executable, str(TOOL)]


class Logging(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.dir = Path(root.name)
        self.events = self.dir / "events"
        self.env = dict(HOME=str(self.dir), PATH="/usr/bin:/bin", IGCC_LOG_DIR=str(self.events),
                        LC_ALL="C", IGCC_CACHE="0")

    def call(self, *args, **extra):
        return subprocess.run([*COMMAND, *args], env={**self.env, **extra},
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

    def test_ring_edges(self):
        for n in [0, 1, 32767, 32768, 32769, 65535, 65536, 65537, 98304, 1048583]:
            with self.subTest(size=n):
                data = (b"abcdefghij0123456789" * (n // 20 + 1))[:n]
                (self.dir/"data").write_bytes(data)
                old = set(self.events.glob("*.json"))
                result = self.call("/bin/sh", "-c", "cat data >&2; exit 5", IGCC_LOG_DETAIL="1")
                self.assertEqual((result.returncode, result.stderr), (5, data))
                new, = set(self.events.glob("*.json"))-old
                event = json.loads(new.read_bytes())
                self.assertEqual(event["stderr_bytes"], n)
                self.assertEqual(event["truncated"], n > 65536)
                self.assertEqual(event["diagnostics"].encode(), data if n <= 65536 else data[:32768]+data[-32768:])

    def test_stdin_and_stdout(self):
        data = b"ab\0xy\xff" * 11000
        p = subprocess.run([*COMMAND, "/bin/cat"], cwd=self.dir, input=data,
                           capture_output=True, env=self.env, timeout=30)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, data, b""))
        self.assertFalse(self.events.exists())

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

    def test_forwarded_signal(self):
        # A finite loop duration prevents a failed test from leaving a worker.
        program = ("from pathlib import Path\nimport time\n"
                   "Path('ready').touch()\ntime.sleep(8)\n")
        proc = subprocess.Popen([*COMMAND, sys.executable, "-c", program],
                                cwd=self.dir, env=self.env, stderr=subprocess.PIPE)
        try:
            end = time.monotonic() + 5
            while not (self.dir/"ready").exists() and proc.poll() is None and time.monotonic() < end:
                time.sleep(0.01)
            self.assertTrue((self.dir/"ready").exists())
            proc.send_signal(signal.SIGTERM)
            _, err = proc.communicate(timeout=5)
            self.assertEqual(proc.returncode, -signal.SIGTERM, err)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
        self.assertEqual(self.records()[0]["code"], -signal.SIGTERM)

    def test_unavailable_compiler(self):
        self.assertEqual(self.call("./missing").returncode, 127)
        (self.dir/"blocked").write_text("exit 0\n")
        self.assertEqual(self.call("./blocked").returncode, 126)

    def test_lost_diagnostics(self):
        cases = [
            (b"\nsample.cc:1: confused by earlier errors, bailing out\n", [], "diagnostic-abort"),
            (b"\n", ["-fdiagnostics-format=json"], "silent-failure"),
            (b"", [], "silent-failure"),
            (b"", ["-fdiagnostics-format=json-file"], "diagnostic-file"),
            (b"\n", ["-fdiagnostics-format=json-file", "-fdiagnostics-format=json"], "silent-failure"),
            (b"ld: cannot write: No space left on device\n", [], "resource"),
            (b"internal compiler error: interrupted\n", [], "internal"),
        ]
        for payload, options, kind in cases:
            with self.subTest(kind=kind):
                old = set(self.events.glob("*.json"))
                (self.dir/"source").write_bytes(payload)
                result = self.call("/bin/sh", "-c", "cat source >&2; exit 1", *options)
                self.assertEqual((result.returncode, result.stderr), (1, payload))
                (event,) = set(self.events.glob("*.json")) - old
                meta = json.loads(event.read_bytes())
                self.assertEqual(meta["kind"], kind)
                self.assertEqual(meta["stderr_bytes"], len(payload))
                self.assertNotIn("diagnostics", meta)

    def test_by_build(self):
        self.assertEqual(json.loads(self.call("--summary", "--json").stdout)["events"], 0)
        self.call("/bin/sh", "-c", "echo 'error: LOCAL-ONLY' >&2; exit 3", IGCC_LOG_DETAIL="1")
        item, = self.records()
        item.pop("build")
        (self.events/"legacy.json").write_text(json.dumps(item))
        for i in range(2):
            (self.events/f"group{i}.json").write_text(json.dumps({**item, "build": str(i)*16}))
        for field in ("tool", "stage", "kind", "bucket", "build"):
            (self.events/(field+".json")).write_text(json.dumps({**item, field: "DO_NOT_SHOW"}))
        (self.events/"recursive.json").write_text("["*3000+"]"*3000)
        joined = self.call("--summary", "--json")
        self.assertNotIn(b"LOCAL-ONLY", joined.stdout)
        self.assertNotIn(b"DO_NOT_SHOW", joined.stdout)
        summary = json.loads(joined.stdout)
        self.assertEqual((summary["events"], summary["ignored"]), (4, 6))
        self.assertEqual(len(summary["groups"]), 1)
        self.assertNotIn("build", summary["groups"][0])
        specific = self.call("--summary", "--by-build", "--json")
        self.assertEqual(specific.stdout, self.call("--summary", "--json", "--by-build").stdout)
        self.assertEqual({row["build"]: row["count"] for row in json.loads(specific.stdout)["groups"]},
                         {None: 2, "0"*16: 1, "1"*16: 1})
        plain = self.call("--summary", "--by-build")
        self.assertIn(b"bucket build", plain.stdout)
        self.assertIn(b"events=4 groups=3 ignored=6", plain.stdout)
        self.assertEqual(self.call("--summary", "--bogus").returncode, 2)

    def test_unrelated_tool(self):
        (self.dir/"igcc").symlink_to(sys.executable)
        self.assertEqual(self.call("./igcc", "-c", "raise SystemExit(1)").returncode, 1)
        self.assertIsNone(self.records()[0]["build"])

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
        for event in self.records():
            self.assertRegex(event["build"], r"^[0-9a-f]{16}$")
            self.assertEqual(event["stage"], "syntax")

    @unittest.skipUnless(Path("/usr/bin/igcc").exists(), "requires igcc installed on Debian")
    def test_real_diagnostic_file(self):
        (self.dir / "problem.cc").write_text("int variable = ;\n")
        result = self.call("ig++", "-fsyntax-only", "-fdiagnostics-format=json-file", "problem.cc")
        self.assertEqual((result.returncode, result.stderr), (1, b""))
        self.assertEqual(self.records()[0]["kind"], "diagnostic-file")
        self.assertTrue(list(self.dir.glob("*.gcc.json")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
