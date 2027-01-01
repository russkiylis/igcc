# SPDX-License-Identifier: GPL-3.0-or-later
"""A retained index is reusable only if the entire persisted snapshot still matches."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

import live
from boundary import FRAME, Product
from frozen import Frozen
from snapshot import save


class Retention(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.src = b"int f();\n"
        context = live.digest(b"configuration")
        blobs = FRAME.pack(1, 0, 1, 1, 0, 3, 1, 2, 0, 0, 0, 0)+b"a", b"abc", b"span 1 1 1\ndone 1 0\n"
        control = Product(0, b"", b"object", b"dependencies", 1, {})
        seal = save(self.root, "A", context, self.src, None, blobs, control, blobs[1], control)
        self.prep = SimpleNamespace(seal=seal, context=context)
        self.frozen = Frozen.open(self.root, self.prep, self.src)

    def check(self):
        return self.frozen.check(self.root, self.prep, self.src)

    def test_refuse_changed_persisted_bytes(self):
        self.assertIs(self.check(), self.frozen.anchor)
        self.assertIsInstance(self.frozen.anchor.index, tuple)
        for part in (self.root/"A").iterdir():
            data = part.read_bytes()
            for variant in (data[:-1], data+b"!", bytes([data[0]^1])+data[1:]):
                part.write_bytes(variant)
                with self.assertRaises(ValueError):
                    self.check()
            part.write_bytes(data)
        self.assertIs(self.check(), self.frozen.anchor)

    def test_refuse_extra_files_and_changed_identity(self):
        (self.root/"A"/"extra").touch()
        with self.assertRaises(ValueError):
            self.check()
        (self.root/"A"/"extra").unlink()
        with self.assertRaises(ValueError):
            self.frozen.check(self.root, self.prep, self.src+b" ")
        self.prep.context = live.digest(b"other")
        with self.assertRaises(ValueError):
            self.check()

    def test_refuse_link_and_permission_drift(self):
        directory = self.root/"A"
        directory.chmod(0o755)
        with self.assertRaises(ValueError):
            self.check()
        directory.chmod(0o700)
        file = directory/"state.bin"
        file.rename(self.root/"target")
        file.symlink_to(self.root/"target")
        with self.assertRaises(OSError):
            self.check()
