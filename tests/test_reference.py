#!/usr/bin/env python3
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import reference


class Reference(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name).resolve()
        self.small = self.path/"input.exp"
        self.small.write_bytes(b"command\n")
        self.big = self.path/"big.C"
        self.big.write_bytes(b"1"*70000)

    def test_sources(self):
        first = reference.tree_digest(self.path)
        self.assertEqual(first["files"], 2)
        self.small.touch()
        self.assertEqual(first, reference.tree_digest(self.path))
        self.assertEqual(reference.sha(self.small, 8), reference.sha(self.small))
        self.assertEqual(reference.sha(self.big, 70000), reference.sha(self.big))
        self.small.write_bytes(b"modified")
        self.assertNotEqual(first, reference.tree_digest(self.path))

    def test_names(self):
        first = reference.tree_digest(self.path)
        self.small.rename(self.path/"other.exp")
        self.assertNotEqual(first, reference.tree_digest(self.path))

    def test_external_link(self):
        (self.path/"bad").symlink_to(Path(__file__).resolve())
        with self.assertRaisesRegex(ValueError, "external"):
            reference.tree_digest(self.path)

    def test_earlier_version(self):
        (self.path/"manifest.json").write_text(json.dumps({"tools": "old", "outcomes": {}}))
        with patch.object(reference, "fingerprint", return_value={"tools": "new"}):
            with self.assertRaisesRegex(ValueError, "changed: tools"):
                reference.verify(self.path, self.path)

    def test_independent_compiler(self):
        records = []
        for label in ("igcc", "ig++", "cc1", "cc1plus"):
            exe = self.path/label
            exe.write_text("candidate "+label)
            records.append(reference.sha(exe)+"  "+str(exe))
        for name in reference.FAMILIES["scopes"]:
            (self.path/name).mkdir()
            (self.path/name/"tools.sha256").write_text("\n".join(records)+"\n")
        self.assertEqual(len(reference.check_candidate(self.path, "scopes", {})), 4)
        expected = {"cc1": reference.sha(self.path/"cc1")}
        with self.assertRaisesRegex(ValueError, "identical to stock"):
            reference.check_candidate(self.path, "scopes", expected)
        (self.path/"cc1").write_text("not the original file")
        with self.assertRaisesRegex(ValueError, "unverified"):
            reference.check_candidate(self.path, "scopes", {})

    def test_counter_restoration(self):
        original = reference.compare_runs.GROUPS
        with self.assertRaises(ValueError):
            with reference.use("scopes"):
                raise ValueError("interrupt")
        self.assertIs(original, reference.compare_runs.GROUPS)


if __name__ == "__main__":
    unittest.main()
