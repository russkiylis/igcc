#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the C launcher's public behavior with a disposable local controller."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from routes import WATCHED, enabled, signature

ROOT = Path(__file__).resolve().parent
ARGS = ["/usr/bin/python3", "-c",
        "import os,sys,json; print(json.dumps([os.getenv('IGCC_LAB_SESSION'),sys.argv[1:]]))",
        "one two", "", "-DTEST=\"a'b\"", "Тест", "-MD", "-MT", "a.o", "-MF", "a.o.d",
        "-o", "a.o", "-c", "/synthetic/source.cpp"]
EXPECTED = (json.dumps([None, ARGS[3:]])+"\n").encode()
CLIENT = None


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux peer credentials")
class TestClient(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory(dir="/tmp")
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.client = CLIENT or cls.root/"launch"
        if not CLIENT:
            subprocess.run(["cc", "-std=c17", "-Wall", "-Wextra", "-Werror", "-O2", "-D_FORTIFY_SOURCE=3",
                            "-Wformat=2", "-fstack-protector-strong", "-Wl,-z,relro,-z,now",
                            ROOT/"client.c", "-o", cls.client, "-lcrypto"], cwd=cls.root, check=True, timeout=60)

    def setUp(self):
        tmp = TemporaryDirectory(dir=self.root)
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name)
        self.endpoint = self.cwd/"control"
        self.env = dict(PATH="/usr/bin:/bin", IGCC_LAB_SESSION=str(self.endpoint), LANG="C.UTF-8")

    def invoke(self, *args, env=None):
        return subprocess.run([self.client, *args], env=self.env if env is None else env, cwd=self.cwd,
                              capture_output=True, timeout=10)

    def exchange(self, response, env=None, args=ARGS):
        env = self.env if env is None else env
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(str(self.endpoint))
            listener.listen(1)
            listener.settimeout(5)
            try:
                with subprocess.Popen([self.client, *args], cwd=self.cwd, env=env, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE) as p:
                    try:
                        conn, _ = listener.accept()
                        with conn:
                            conn.settimeout(5)
                            data = conn.recv(32, socket.MSG_WAITALL)
                            self.assertEqual(data, signature(self.cwd, args, env))
                            if response:
                                conn.sendall(response)
                            conn.shutdown(socket.SHUT_WR)
                            self.assertEqual(conn.recv(1024), b"")
                        out, err = p.communicate(timeout=5)
                    finally:
                        if p.poll() is None:
                            p.kill()
            finally:
                self.endpoint.unlink()
        return p.returncode, out, err

    def test_cold_passthrough(self):
        for env in (self.env, {"PATH": self.env["PATH"]}):
            p = self.invoke(*ARGS, env=env)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, EXPECTED, b""))

    def test_checked_direct(self):
        self.assertEqual(self.exchange(b"D"), (0, EXPECTED, b""))

    def test_completed(self):
        self.assertEqual(self.exchange(b"C"), (0, b"", b""))

    def test_uncertain_completion_stops(self):
        for reply in (b"", b"?"):
            code, out, err = self.exchange(reply)
            self.assertEqual((code, out), (1, b""))
            self.assertIn(b"session interrupted", err)

    def test_environment_and_argument_boundaries(self):
        values = {k: "" for k in WATCHED if k not in ("LD_PRELOAD", "LD_AUDIT")}
        values.update(self.env, CPLUS_INCLUDE_PATH="local:other path", IGCC_GCC="16", GCC_COLORS="error=32")
        self.assertEqual(self.exchange(b"C", values), (0, b"", b""))
        self.assertEqual(self.exchange(b"C", args=[*ARGS[:3], "one", "two", *ARGS[5:]]), (0, b"", b""))
        args = list(ARGS)
        args[3] = os.fsdecode(b"\xff example")
        self.assertEqual(self.exchange(b"C", args=args), (0, b"", b""))

    def test_noncompile_and_exit_status(self):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.bind(str(self.endpoint))
            sock.listen(1)
            self.assertEqual(self.invoke("/bin/echo", "ok").stdout, b"ok\n")
            self.assertEqual(self.invoke("/usr/bin/python3", "-c", "raise SystemExit(47)").returncode, 47)
            self.assertEqual(self.invoke().returncode, 2)
            self.assertEqual(self.invoke(self.cwd/"missing").returncode, 127)
            self.assertEqual(self.invoke(self.cwd).returncode, 126)
            sock.setblocking(False)
            with self.assertRaises(BlockingIOError):
                sock.accept()


class TestReferences(unittest.TestCase):
    def test_independent_encoding(self):
        cwd = Path("/example")
        env = {"PATH": "", "IGCC_GCC": "16"}
        fields = [os.fsencode(cwd)]
        for k in WATCHED:
            fields.extend([b"1", os.fsencode(env[k])] if k in env else [b"0"])
        fields.extend(os.fsencode(x) for x in ARGS)
        self.assertEqual(signature(cwd, ARGS, env), sha256(b"\0".join(fields)+b"\0").digest())
        self.assertNotEqual(signature(cwd, ARGS, env), signature(cwd, ARGS, {"IGCC_GCC": "16"}))

    def test_nondefault_driver_does_not_share(self):
        for value in ("system", "13", "14", "15"):
            self.assertFalse(enabled({"IGCC_GCC": value}))
        self.assertTrue(enabled({"IGCC_GCC": "16"}))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--client", type=Path, help="test an existing packaged launcher")
    args, rest = parser.parse_known_args()
    CLIENT = args.client.resolve() if args.client else None
    unittest.main(argv=[sys.argv[0], *rest])
