# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the pinned job interface without a compiler or Qt checkout."""
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_varasm import ROWS, encode, local

s = local("run_settings")
from driver import Job


class SourcePins(unittest.TestCase):
    def test_agree_with_ordinary_controls(self):
        path = Path(__file__).resolve().parents[1] / "results/chain.json"
        rows = json.loads(path.read_bytes())
        self.assertEqual([row["step"] for row in rows], list("ABC"))
        for row in rows:
            step = row["step"]
            self.assertEqual(s.SOURCES[step], row["rows"][step]["source"])
            self.assertEqual(s.OPTIONS, row["profile"]["options"])


class Settings(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.out = Path(stack.enter_context(TemporaryDirectory())).resolve() / "new"
        self.calls = []
        self.error = None
        self.inputs = {k: k.encode() for k in "ABC"}
        stack.enter_context(patch.object(s, "SOURCES", {k: s.digest(v) for k, v in self.inputs.items()}))
        stack.enter_context(patch.object(s.r, "compiler",
                                         lambda p: dict(cc1plus=str(p), target="x86_64-linux-gnu")))
        stack.enter_context(patch.object(s.r, "unpack", lambda root, archive: None))
        stack.enter_context(patch.object(s.r, "group", self.group))
        stack.enter_context(patch.object(s.r, "versions", lambda original: self.inputs))
        stack.enter_context(patch.object(s.subprocess, "run", self.invoke))

    def group(self, root, name):
        self.assertEqual(name, "lua")
        src = root / "ide" / s.r.INPUT
        src.parent.mkdir(parents=True)
        src.write_bytes(b"A")
        self.header = root / "header.h"
        self.header.write_bytes(b"test")
        self.job = Job(root, src, root, ["-O0"], 0)
        return [self.job], {"options": s.OPTIONS}

    def invoke(self, cmd, **kwargs):
        n = len(self.calls)
        env = kwargs["env"].copy()
        path = env.pop("IGCC_VARASM_LOG", None)
        self.assertEqual(env, s.r.ENV)
        self.assertEqual(cmd, self.job.command(s.r.TOOL if n % 3 == 0 else Path("/trial"), True))
        self.assertEqual(path is None, n % 3 == 0)
        self.calls.append(path)
        error = self.error if n == 2 else None
        if path:
            rows = ROWS.copy()
            if error == "trace":
                rows[10] = (*rows[10][:-1], 42)
            Path(path).write_bytes(encode(rows))
        self.job.asm.write_bytes(b".LC0:\n.LC1:\n" + self.job.source.read_bytes()
                                 + (b"extra" if error == "asm" else b""))
        self.job.dep.write_bytes(f"sample.o: {self.job.source} {self.header}\n".encode()
                                 + (b"extra" if error == "deps" else b""))
        if error == "headers":
            self.header.write_bytes(b"changed")
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"warn" if error == "stderr" else b"")

    def run_case(self):
        return s.run(Path("/unused.tar.gz"), Path("/trial"), self.out)

    def test_all(self):
        doc = self.run_case()
        self.assertEqual(len(self.calls), 9)
        self.assertIsNone(doc["first_difference"]["AC"]["event"])
        self.assertEqual(doc["rows"]["C"]["numbers"]["emitted_lc"], 2)
        self.assertEqual(doc["rows"]["A"]["numbers"]["reserved_total"], 4)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["A.bin", "B.bin", "C.bin"])
        with self.assertRaises(ValueError):
            self.run_case()

    def test_refuse(self):
        for error in ("asm", "deps", "stderr", "headers", "trace"):
            self.out = self.out.with_name(error)
            self.error = error
            self.calls.clear()
            with self.subTest(error=error), self.assertRaises(ValueError):
                self.run_case()
            self.assertFalse((self.out / "work").exists())
            self.assertEqual(len(self.calls), 3)

    def test_actual_definitions(self):
        for data in (b".LC0:\n", b".LC1:\n.LC0:\n", b".LC0:\n.LC1:\n.LC0:\n"):
            with self.assertRaises(ValueError):
                s.accounting(ROWS, data)
        result = s.accounting(ROWS[:7] + ROWS[8:15] + ROWS[16:], b".LC0:\n\t.long .LC1\n")
        self.assertEqual(result["first_unused"], [1])


if __name__ == "__main__":
    unittest.main()
