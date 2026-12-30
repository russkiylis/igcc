#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline fixtures for private command slots. No Qt or compiler required."""
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import slots
from slots import Slots, action, digest, native

OLD = b"#define QT_FEATURE_datestring 1\n"
NEW = b"#define QT_FEATURE_datestring -1\n"
OUTPUT = b"example product"


class Store(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory(dir=slots.HERE))
        self.enterContext(chdir(folder))
        self.enterContext(patch.multiple(slots, BEFORE=digest(OLD), AFTER=digest(NEW)))
        self.src = Path("unit.cc")
        self.src.write_bytes(b'#include "qtcore-config.h"\nint count;\n')
        header = Path("qtcore-config.h")
        header.write_bytes(OLD)
        self.id = header.stat().st_dev,header.stat().st_ino
        self.tool = SimpleNamespace(header=header,output=Path("file.o"),
            tool=SimpleNamespace(env={"LC_ALL":"C"},identities={"trial":"synthetic"}),
            command=lambda src,trace:["fixture",src.name,trace])
        self.path = Path("cache")
        self.bank = Slots(self.path,create=True)
        self.result = (0,b"",OUTPUT,b"file.o: unit.cc qtcore-config.h\n")

    def start(self, seq="d", visits=1):
        Path("events").write_bytes(b"regions 1\n"+(b"f %d %d %d\n"%(*self.id,len(OLD)))*visits
                                   +b"end %d 0\n"%visits)
        Path("features.log").write_bytes(b"features 1\n"+b"".join(
            b"%s %d %d QT_FEATURE_datestring\n"%(k.encode(),*self.id) for k in seq)+b"end %d\n"%len(seq))
        Path("search").write_bytes(b"\0".join((b"lookups 1",b"hunit.cc",b"hqtcore-config.h",
            b"hoptional.h",b"inewdir",b"end 4",b"")))
        pin, evidence = self.bank.publish(self.tool,self.src,self.result,True)
        self.key = action(self.tool,self.src)
        self.bank.commit(dict(format=1,lookup={self.key:pin}))
        self.tool.header.write_bytes(NEW)
        return evidence

    def lookup(self):
        fresh = Slots(self.path)
        idx = fresh.load()
        return fresh.lookup(self.tool,self.src,idx["lookup"])

    def test_restored(self):
        self.assertEqual(self.start(), dict(sequence="d", visits=1, rule="candidate"))
        reason, payload = self.lookup()
        self.assertEqual(reason,"candidate")
        Slots(self.path).restore(self.tool,payload)
        self.assertEqual(self.tool.output.read_bytes(),OUTPUT)
        self.assertEqual(native.DEP.read_bytes(), self.result[-1])

    def test_duplicate_payload(self):
        pin = self.bank.put(OUTPUT)
        self.assertEqual(pin,self.bank.put(OUTPUT))
        self.assertEqual(len(list(self.bank.blobs.glob("*/*"))),1)
        self.assertEqual(self.bank.get(pin),OUTPUT)

    def test_seen(self):
        self.start("du")
        self.assertEqual(self.lookup(),("observed",None))

    def test_negative_read(self):
        self.start("nd")
        self.assertEqual(self.lookup(),("observed",None))

    def test_repeated_unread(self):
        self.start("dd",2)
        self.assertEqual(self.lookup(),("visit-count",None))

    def test_redefined(self):
        self.start("dd")
        self.assertEqual(self.lookup(),("definition-history",None))

    def test_stack(self):
        self.start("dxx")
        self.assertEqual(self.lookup(),("definition-history",None))

    def test_changed_context(self):
        self.start()
        self.tool.tool.env["LC_ALL"]="changed"
        with self.assertRaises((FileNotFoundError,KeyError)):
            self.lookup()

    def test_changed_inputs(self):
        self.start()
        Path("optional.h").write_bytes(b"")
        self.assertEqual(self.lookup(),("changed-input",None))
        Path("optional.h").unlink()
        self.tool.header.write_bytes(NEW+b"\n")
        self.assertEqual(self.lookup(),("changed-input",None))
        self.tool.header.write_bytes(NEW)
        self.src.write_bytes(self.src.read_bytes()+b"int other;\n")
        self.assertEqual(self.lookup(),("changed-input",None))

    def test_new_search_root(self):
        self.start()
        Path("newdir").mkdir()
        self.assertEqual(self.lookup(),("changed-input",None))

    def test_replaced_header(self):
        self.start()
        replacement = Path("alias.h")
        replacement.write_bytes(NEW)
        replacement.replace(self.tool.header)
        self.assertEqual(self.lookup(),("changed-input",None))

    def test_shared_header(self):
        self.start()
        Path("alias.h").hardlink_to(self.tool.header)
        with self.assertRaises(ValueError):
            self.lookup()

    def test_incomplete_generation(self):
        with self.assertRaises(FileNotFoundError):
            self.lookup()

    def test_corrupt_ready(self):
        self.start()
        (self.path/"ready").write_bytes(b"../../other")
        with self.assertRaises(ValueError):
            self.lookup()

    def test_corrupt_manifest(self):
        self.start()
        slots.shard(self.bank.before,self.key).write_bytes(b"{}")
        with self.assertRaises(ValueError):
            self.lookup()

    def test_corrupt_product(self):
        self.start()
        _,payload = self.lookup()
        slots.shard(self.bank.blobs,payload[0]).write_bytes(b"other")
        with self.assertRaises(ValueError):
            self.bank.restore(self.tool,payload)
        self.assertFalse(self.tool.output.exists())

    def test_corrupt_search_log(self):
        self.start()
        key = digest(Path("search").read_bytes())
        slots.shard(self.bank.blobs,key).write_bytes(b"")
        with self.assertRaises(ValueError):
            self.lookup()


if __name__=="__main__":
    unittest.main()
