# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from unittest import TestCase,main

import audit_compact as a
import test_pack as t


class StorageAudit(TestCase):
    def setUp(self):
        t.fixture(self,True)
        self.packed=a.p.run(self.dest,t.t.INPUTS,self.docs,self.src)
        self.reopened=a.p.run(self.dest,t.t.INPUTS,self.docs)

    def verify(self,first=None,second=None):
        return a.verify(a.canonical(first or self.packed),self.rows,
                        a.canonical(second or self.reopened))

    def test_storage(self):
        self.assertEqual(self.verify()["compared_files"],15)
        self.assertEqual(a.verify(a.canonical(self.packed),self.rows),self.packed["total"])
        self.assertTrue(a.plausible_lengths(2997,9))
        self.assertFalse(a.plausible_lengths(30000,3))

    def test_corrupt_reports(self):
        raw=a.canonical(self.packed)
        for damaged in (raw[:-2],raw.replace(b'"format":1',b'"format":1,"format":1'),raw+b"{}"):
            with self.assertRaises(ValueError):
                a.verify(damaged,self.rows)
        path=self.dest/"first.json"
        path.write_bytes(raw)
        self.assertEqual(a.content(path,a.digest(raw)),raw)
        with self.assertRaises(ValueError):
            a.content(path,a.digest(raw+b" "))

    def test_roundtrip_binding(self):
        for field in ("compact_files","seal","compact_seal","original_bytes","compared_files"):
            bad=deepcopy(self.reopened)
            x=bad["rows"]["C"]
            if isinstance(x[field],str):
                x[field]=a.digest(b"other")
            else:
                x[field]+=1
                bad["total"][field]+=1
            with self.subTest(field=field),self.assertRaises(ValueError):
                self.verify(second=bad)

    def test_wrong_bytes(self):
        for field in ("original_bytes","compact_files","compared_files","compact_payload_z",
                      "source_allocated","source_files","independent_payload_z"):
            first=deepcopy(self.packed)
            first["rows"]["A"][field]+=100
            if field in first["total"]:
                first["total"][field]+=100
            with self.subTest(field=field),self.assertRaises(ValueError):
                a.check(first,self.rows)
        for key in ("assembly.z","state.z"):
            first=deepcopy(self.packed)
            first["rows"]["C"]["fragments"][key]=1
            with self.assertRaises(ValueError):
                a.check(first,self.rows)

    def test_counters(self):
        for field in ("header_exceptions","payload_exceptions","restore_and_check_ns","encode_and_sync_ns"):
            for value in (True,-1,1.5,1<<64):
                first=deepcopy(self.packed)
                first["rows"]["B"][field]=value
                with self.subTest(field=field,value=value),self.assertRaises(ValueError):
                    self.verify(first)
        for field in self.packed["total"]:
            first=deepcopy(self.packed)
            first["total"][field]+=1
            with self.subTest(field=field),self.assertRaises(ValueError):
                self.verify(first)


if __name__=="__main__":
    main()
