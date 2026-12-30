#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline refusal checks on generated tiny private inputs."""
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import native
from native import HERE, KEY, digest, gate, lookup, proof, publish, restore
from restart import commit, load

ORIGINAL = b"#define QT_FEATURE_permissions 1\n"


def feature(seq, identity):
    return (b"features 1\n" + b"".join(b"%s %d %d %s\n" % (bytes([c]), *identity, KEY) for c in seq)
            + b"end %d\n" % len(seq))


def region(identity, visits=1):
    return (b"regions 1\n" + (b"f %d %d %d\n" % (*identity, len(ORIGINAL)))*visits
            + b"end %d 0\n" % visits)


class Tests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=HERE)
        self.addCleanup(temp.cleanup)
        cwd = chdir(temp.name)
        cwd.__enter__()
        self.addCleanup(cwd.__exit__, None, None, None)
        self.src = Path("unit.cc")
        self.src.write_bytes(b'#include "qtcore-config.h"\nint result;\n')
        selected = Path("qtcore-config.h")
        selected.write_bytes(ORIGINAL)
        st = selected.stat()
        self.id = st.st_dev, st.st_ino
        self.bank = Path("bank")
        self.bank.mkdir(mode=0o700)
        self.key = digest(b"immutable command")
        self.pair = (b"new object", b"file.o: unit.cc qtcore-config.h\n")
        self.test = SimpleNamespace(header=selected, output=Path("file.o"), action=lambda src:self.key,
                                    outputs=lambda:self.pair)
        Path("events").write_bytes(region(self.id))
        Path("features.log").write_bytes(feature(b"d", self.id))
        Path("search").write_bytes(b"\0".join((b"lookups 1", b"hunit.cc", b"hqtcore-config.h",
            b"hoptional.h", b"inewdir", b"end 4", b"")))

    def switch(self):
        pin, row = publish(self.test, self.src, self.bank)
        self.assertEqual(row, dict(sequence="d", visits=1, reason="candidate"))
        self.index = {self.key:pin}
        self.test.header.write_bytes(gate.switch(ORIGINAL, KEY))

    def current(self):
        return lookup(self.test, self.src, self.bank, self.index)

    def test_restore(self):
        self.switch()
        decision, payload = self.current()
        self.assertEqual(decision, "candidate")
        restore(self.test, payload)
        self.assertEqual((self.test.output.read_bytes(), native.DEP.read_bytes()), self.pair)

    def test_private_prefix(self):
        qt = Path("/")/native.QT
        local = Path("/scratch/qt6")
        source = Path("/scratch/src")
        external = "-isystem/private-package" + str(qt) + "/QtCore/6.8.2"
        def substitute(flag):
            return native.relocate(flag, qt, local, source)
        self.assertEqual(substitute(external), external)
        self.assertEqual(substitute("-isystem"+str(qt)), "-isystem/scratch/qt6")
        self.assertEqual(substitute("-isystem"+str(qt)+"/QtCore"), "-isystem/scratch/qt6/QtCore")
        self.assertEqual(substitute("-I../src/types"), "-I/scratch/src/types")

    def test_new_negative(self):
        self.switch()
        Path("optional.h").write_bytes(b"")
        self.assertEqual(self.current(), ("inputs", None))
        Path("optional.h").unlink()
        Path("newdir").mkdir()
        self.assertEqual(self.current(), ("inputs", None))

    def test_changed_main(self):
        self.switch()
        self.src.write_bytes(self.src.read_bytes()+b"int other;\n")
        self.assertEqual(self.current(), ("inputs", None))

    def test_other_edit(self):
        self.switch()
        self.test.header.write_bytes(self.test.header.read_bytes()+b"\n")
        self.assertEqual(self.current(), ("inputs", None))

    def test_replaced_inode(self):
        self.switch()
        other = Path("other.h")
        other.write_bytes(self.test.header.read_bytes())
        other.replace(self.test.header)
        self.assertEqual(self.current(), ("inputs", None))

    def test_visit_and_history(self):
        def reason(seq=b"d", visits=1, target=None):
            return proof(ORIGINAL, self.id, (region(self.id,visits), b"", feature(seq,target or self.id)))["reason"]
        self.assertEqual(reason(), "candidate")
        self.assertEqual(reason(target=(self.id[0], 0)), "definition-history")
        self.assertEqual(reason(b"du"), "observed")
        self.assertEqual(reason(b"nd"), "observed")
        self.assertEqual(reason(b"dx"), "definition-history")
        self.assertEqual(reason(b"dd"), "definition-history")
        self.assertEqual(reason(b"ddu", 2), "visit-count")
        self.assertEqual(reason(b"d", 2), "visit-count")

    def test_incomplete_logs(self):
        for i in (0, 2):
            logs = [region(self.id), b"", feature(b"d",self.id)]
            logs[i] = logs[i][:-1]
            with self.assertRaises(ValueError):
                proof(ORIGINAL, self.id, logs)

    def test_changed_manifest_and_inputs(self):
        self.switch()
        for part in ("meta", "dep", "selected", *native.LOGS):
            path = self.bank/self.key/part
            data = path.read_bytes()
            path.write_bytes(data+b"!")
            with self.assertRaises(ValueError, msg=part):
                self.current()
            path.write_bytes(data)
        self.assertEqual(self.current()[0], "candidate")

    def test_bad_object(self):
        self.switch()
        _, payload = self.current()
        (self.bank/self.key/"product").write_bytes(b"wrong")
        with self.assertRaises(ValueError):
            restore(self.test, payload)
        self.assertFalse(self.test.output.exists())

    def test_index_recovery(self):
        self.switch()
        folder = Path("index")
        commit(folder, self.index)
        self.assertEqual(load(folder), self.index)
        pin = (folder/"id").read_text()
        (folder/pin).write_text("{}")
        with self.assertRaises(ValueError):
            load(folder)
        (folder/"id").write_text("../unit.cc")
        with self.assertRaises(ValueError):
            load(folder)


if __name__ == "__main__":
    unittest.main()
