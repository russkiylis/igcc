#!/usr/bin/env python3
"""Exercise the reversible host journal in a private fake home, without root."""
import io
from contextlib import redirect_stdout, redirect_stderr
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import stand


class Journal(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name).resolve()
        self.root = stand.user_directory(self.home, "test", True)
        self.env = stand.isolated(self.root)
        self.before = {"pkg/stable": ["1", "install ok installed"], "manual/stable": True}
        stand.save(self.root/"before.json", self.before)
        stand.save(self.root/"host.json", dict(root=str(self.root), uid=stand.os.getuid()))
        (self.root/"work").mkdir()
        stand.journal(self.root, "init")

    def call(self, action="audit", details=(), state=None):
        stream = io.StringIO()
        with patch.object(stand, "inventory", return_value=self.before if state is None else state), \
                redirect_stdout(stream), redirect_stderr(stream):
            return stand.audit(self.root, self.env, action, list(details))

    def test_paths(self):
        for key in stand.ISOLATED:
            self.assertIn(self.root, Path(self.env[key]).parents)
        for name in ("../escape", "/tmp", ".", "..", "a/b", ""):
            with self.assertRaises(ValueError):
                stand.user_directory(self.home, name, True)
        with self.assertRaises(FileExistsError):
            stand.user_directory(self.home, "test", True)
        (self.root.parent/"other").symlink_to(self.home)
        with self.assertRaises(ValueError):
            stand.user_directory(self.home, "other")

    def test_unrelated_package_and_hold(self):
        self.assertEqual(self.call(), 0)
        for state in ({}, dict(self.before, **{"pkg/manual-addition": ["1", "install ok installed"]}),
                      {"pkg/stable": self.before["pkg/stable"]},
                      dict(self.before, **{"hold/stable": True}), dict(self.before, **{"tool/a": "edited"})):
            self.assertEqual(self.call(state=state), 3)
        self.assertEqual(stand.read(self.root/"before.json"), self.before)

    def test_plan(self):
        self.assertEqual(self.call("plan", ["config", "record change", "restore backup"]), 0)
        self.assertEqual(self.call(), 3)
        with self.assertRaises(ValueError):
            self.call("plan", ["config", "another", "undo"])
        with self.assertRaises(ValueError):
            self.call("reverted", ["unknown", "claimed"])
        self.assertEqual(self.call("reverted", ["config", "checksum restored"]), 0)
        self.assertEqual(self.call(), 0)

    def test_command(self):
        self.assertEqual(self.call("run", ["/bin/sh", "-c", 'printf "%s" "$TMPDIR" > here']), 0)
        self.assertEqual((self.root/"work/here").read_text(), self.env["TMPDIR"])
        self.assertEqual(self.call("run", ["/bin/sh", "-c", "exit 7"]), 7)
        entries = [json.loads(x) for x in (self.root/"journal.jsonl").read_text().splitlines()]
        self.assertEqual([e["code"] for e in entries if e["action"] == "finish"], [0, 7])
        self.assertEqual(self.call(), 0)
        stand.journal(self.root, "start")
        self.assertEqual(self.call(), 3)


if __name__ == "__main__":
    unittest.main()
