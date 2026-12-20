#!/usr/bin/env python3
"""End-to-end events including binary stderr, parallelism and compiler feedback."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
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


class InstallationGuard(unittest.TestCase):
    """Exercise the read-only maintainer script with a fake package database."""
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root / "usr/bin/igcc-log"
        self.file.parent.mkdir(parents=True)
        query = self.root / "dpkg-query"
        query.write_text("""#!/bin/sh
case "$1" in
    -W)
        test "$3" = igcc-lab || exit 2
        case "$STATE" in
            absent) exit 1 ;;
            broken-db) exit 2 ;;
            *) echo "$STATE" ;;
        esac ;;
    -S)
        test -n "$OWNER" || exit 1
        echo "$OWNER: $2" ;;
    *) exit 2 ;;
esac
""")
        query.chmod(0o700)

    def invoke(self, operation="install", state="absent", owner=""):
        env = dict(DPKG_ROOT=str(self.root), STATE=state, OWNER=owner, PATH=str(self.root))
        guard = Path(__file__).resolve().with_name("preinst")
        return subprocess.run(["/bin/sh", guard, operation], cwd=self.root, env=env,
                              capture_output=True, timeout=10)

    def test_lab_not_removed(self):
        for state in ("installed", "unpacked", "half-installed", "triggers-pending", "broken-db"):
            with self.subTest(state=state):
                out = self.invoke(state=state)
                self.assertNotEqual(out.returncode, 0)
                self.assertIn(b"igcc-lab", out.stderr)
        for state in ("absent", "not-installed", "config-files"):
            self.assertEqual(self.invoke(state=state).returncode, 0)
        self.assertEqual(self.invoke(operation="abort-upgrade", state="installed").returncode, 0)

    def test_foreign_paths_and_own_upgrade(self):
        self.file.write_bytes(b"leave this in place")
        self.assertNotEqual(self.invoke().returncode, 0)
        for owner in ("", "igcc-lab", "another-package"):
            self.assertNotEqual(self.invoke("upgrade", owner=owner).returncode, 0)
        for owner in ("igcc-log", "igcc-log:amd64", "igcc-log:arm64"):
            self.assertEqual(self.invoke("upgrade", owner=owner).returncode, 0)
        self.assertEqual(self.file.read_bytes(), b"leave this in place")
        self.file.unlink()
        self.file.symlink_to("missing-entry")
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertTrue(self.file.is_symlink())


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

    def test_versioned_driver_and_dialect_allowlist(self):
        name = self.dir/"ig++-16"
        name.symlink_to("/usr/bin/false")
        r = self.call(str(name), "-std=c++03", "-std=gnu++2c", "-std=c++26",
                      "-std=secret", "-DPRIVATE=1", "project.cpp")
        self.assertNotEqual(r.returncode, 0)
        event, = self.records()
        self.assertEqual(event["tool"], "ig++-16")
        self.assertEqual(event["options"], ["-std=c++03", "-std=gnu++2c", "-std=c++26"])
        self.assertIsNone(event["build"])
        for secret in ("secret", "PRIVATE", "project.cpp", str(self.dir)):
            self.assertNotIn(secret, json.dumps(event))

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

    def trace_event(self, raw, detail=False):
        (self.dir/"trace").write_bytes(raw)
        existing = set(self.events.glob("*.json"))
        p = self.call("/bin/sh", "-c", "cat trace >&2; exit 4", "-DMY_KEY=private_argument",
                      IGCC_LOG_DETAIL=str(int(detail)))
        self.assertEqual((p.returncode, p.stdout, p.stderr), (4, b"", raw))
        event, = set(self.events.glob("*.json")) - existing
        return json.loads(event.read_bytes())

    def test_internal_groups_private(self):
        def trace(name, address, caller=b"build_call", last=b"private_tail"):
            return (b"/private/" + name + b".cpp:3:1: internal compiler error: " + name +
                    b"\n   3 | " + name + b"(secret_source);\n"
                    b"0x123456 fancy_abort(char const*)\n"
                    b"\x1b[01m0x" + address + b" gcc_private::expand_call(" + name + b"*)\x1b[0m\n"
                    b"\t/private/" + name + b"/gcc/tree.cc:800\n"
                    b"0xabc10 " + caller + b" [clone .isra.4]\n"
                    b"0xfedc1 check_expr\n0xc0ffe process_expr(tree_node*)\n"
                    b"0xabcde " + last + b"\nPlease submit a full bug report,\n")

        a = self.trace_event(trace(b"private_alpha", b"facade01"))
        b = self.trace_event(trace(b"private_beta", b"faded777", last=b"unrelated"))
        c = self.trace_event(trace(b"private_beta", b"faded777", caller=b"other_caller"))
        self.assertEqual((a["schema"], a["kind"]), (1, "internal"))
        digest = sha256(b"internal/frames-v1/gcc_private::expand_call\x00build_call"
                        b"\x00check_expr\x00process_expr").hexdigest()[:20]
        self.assertEqual((a["bucket"], b["bucket"]), (digest, digest))
        self.assertNotEqual(a["bucket"], c["bucket"])
        detail = self.trace_event(trace(b"private_beta", b"facade01"), detail=True)
        self.assertIn("secret_source", detail["diagnostics"])
        text = self.call("--summary").stdout
        report = self.call("--summary", "--by-build", "--json").stdout
        self.assertEqual([g["count"] for g in json.loads(report)["groups"]], [3, 1])
        for payload in (json.dumps([a, b, c]).encode(), report, text):
            for secret in (b"private", b"secret_source", b"expand_call", b"build_call",
                           b"other_caller", b"facade01", b"faded777", b"tree.cc", b"MY_KEY"):
                self.assertNotIn(secret, payload)

    def test_internal_fallback_and_legacy(self):
        header = b"internal compiler error: compiler failure\n"
        digest = sha256(b"internal/" + header.rstrip()).hexdigest()[:20]
        for suffix in (b"", b"0xffff only_one\n\t/hidden/unit.cc:2\n",
                       b"0x4000 /path/private.cc\n0x4100 not a frame\n",
                       b"Please submit a full bug report,\n0xa foo\n0xb bar\n"):
            self.assertEqual(self.trace_event(header + suffix)["bucket"], digest)
        # Joining the retained head and tail would incorrectly create two frames.
        head = (header + b"0x4010 first_frame\n").ljust(32767, b" ") + b"\n"
        raw = head + b"omitted" + b"0x4000 second_frame\n".ljust(32768)
        self.assertEqual(self.trace_event(raw)["bucket"], digest)
        legacy = dict(schema=1, tool="other", stage="object", kind="internal", bucket=digest)
        (self.events/"old.json").write_text(json.dumps(legacy))
        result = json.loads(self.call("--summary", "--json").stdout)
        self.assertEqual((result["events"], result["ignored"]), (6, 0))
        self.assertEqual(result["groups"], [dict(count=6, **{k: v for k, v in legacy.items()
                                                           if k != "schema"})])

    def test_system_compiler(self):
        compiler = next((f for f in ("/usr/bin/gcc-14", "/usr/bin/cc") if Path(f).is_file()), None)
        if not compiler:
            self.skipTest("system C compiler unavailable")
        bad = self.dir / "private_source.c"
        bad.write_text("int f(void){return private_symbol;}\n")
        command = [compiler, "-fsyntax-only", "-DMY_KEY=private_value", bad.name]
        ref = subprocess.run(command, cwd=self.dir, env=self.env, capture_output=True, timeout=30)
        result = self.call(*command)
        self.assertNotEqual(ref.returncode, 0)
        self.assertIn(b"private_symbol", ref.stderr)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (ref.returncode, ref.stdout, ref.stderr))
        event, = self.records()
        self.assertEqual((event["stage"], event["code"], event["build"]),
                         ("syntax", ref.returncode, None))
        self.assertNotIn("private_", json.dumps(event))
        self.assertNotIn(b"private_", self.call("--summary", "--json").stdout)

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
        result = self.call("ig++", "-fsyntax-only", "-fdiagnostics-format=sarif-file", "problem.cc")
        self.assertEqual((result.returncode, result.stderr), (1, b""))
        self.assertEqual(self.records()[0]["kind"], "diagnostic-file")
        self.assertTrue(list(self.dir.glob("*.sarif")))

    @unittest.skipUnless(Path("/usr/bin/ig++-16").exists(), "requires native igcc 16 on Debian")
    def test_compatibility_identity(self):
        (self.dir/"private.cc").write_text("int answer = missing_private_name;\n")
        for compiler, setting, disabled in (("ig++-14", "16", "0"), ("ig++", "14", "0"),
                                             ("ig++", "system", "0"), ("ig++-14", "14", "1"),
                                             ("ig++-16", "14", "0")):
            result = self.call(compiler, "-std=c++20", "-fsyntax-only", "private.cc",
                               IGCC_GCC=setting, IGCC_DISABLE=disabled)
            self.assertNotEqual(result.returncode, 0)
        records = self.records()
        self.assertEqual(sorted(r["tool"] for r in records), ["g++", "g++", "ig++-14", "ig++-14", "ig++-16"])
        self.assertEqual([r["tool"] for r in records if r["build"]], ["ig++-16"])
        self.assertNotIn("private", json.dumps(records))


if __name__ == "__main__":
    unittest.main(verbosity=2)
