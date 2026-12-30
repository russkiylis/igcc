#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline checks of the secondary ELF analysis and public Mac evidence."""
import gzip
import json
from pathlib import Path
import struct
import unittest

import audit
from slots import digest
from verify import validate


def fixture(text=b"A",debug=b"B",data=b"C",rel=b"D",sym=b"E"):
    names = b"\0.shstrtab\0.text\0.debug_info\0.data\0.rela.text\0.strtab\0"
    fields = ((b".shstrtab",3,0,names),(b".text",1,6,text),(b".debug_info",1,0,debug),
              (b".data",1,3,data),(b".rela.text",4,0,rel),(b".strtab",3,0,sym))
    headers = bytes(64)
    payload = b""
    for name,typ,flags,value in fields:
        headers += struct.pack("<IIQQQQIIQQ",names.index(name+b"\0"),typ,flags,0,64+len(payload),
                               len(value),0,0,1,0)
        payload += value
    return struct.pack("<16sHHIQQQIHHHHHH",b"\x7fELF\x02\x01",1,62,1,0,0,64+len(payload),0,
                       64,0,0,64,len(fields)+1,1)+payload+headers


class Differences(unittest.TestCase):
    def test_categories(self):
        original = fixture()
        self.assertEqual(audit.elf_difference(original,original),[])
        for field,name in (("text","executable"),("data","allocated-data"),("debug","debug"),
                           ("rel","relocations"),("sym","other")):
            with self.subTest(field=field):
                self.assertEqual(audit.elf_difference(original,fixture(**{field:b"different"})),[name])

    def test_unsupported_object(self):
        for invalid in (b"x"+fixture()[1:],fixture()[:-1]):
            with self.assertRaises(ValueError):
                audit.elf_sections(invalid)

    def test_mac_report(self):
        root = Path(__file__).resolve().parent
        raw = (root/"mac.json.gz").read_bytes()
        data = json.loads(gzip.decompress(raw))
        validate(data)
        extra = json.loads((root/"mac-audit.json").read_bytes())
        self.assertEqual(extra["format"],1)
        self.assertEqual(extra["report"],digest(raw))
        self.assertEqual(extra["script"],digest(Path(audit.__file__).read_bytes()))
        self.assertEqual(extra["labels"],digest(Path(audit.labels.__file__).read_bytes()))
        self.assertEqual(set(extra["changed"]),set(data["summary"]["changed_products"])|
                         set(data["summary"]["changed_deps"]))
        for name,row in extra["changed"].items():
            self.assertEqual(row["product"],name in data["summary"]["changed_products"])
            self.assertEqual(row["deps"],name in data["summary"]["changed_deps"])
        self.assertEqual(extra["pairs"]+len(extra["unavailable"])+
                         data["summary"]["decisions"]["candidate"],len(data["rows"]))
        self.assertEqual(extra["unavailable"],["sharedmemory_unix.cpp"])
        self.assertEqual(extra["pairs"],5)
        self.assertEqual(data["summary"]["changed_products"],
                         ["inputeventcommand.cpp","nodeinstanceserverinterface.cpp"])
        self.assertEqual(data["summary"]["changed_deps"],[])
        self.assertTrue(all(not result["labels_only"] for result in extra["changed"].values()))

    def test_previous_screen(self):
        root = Path(__file__).resolve().parent
        data = json.loads(gzip.decompress((root/"mac.json.gz").read_bytes()))
        screen = json.loads(gzip.decompress((root.parent/"featurewide"/"mac.json.gz").read_bytes()))
        self.assertEqual(data["context"]["images"],screen["images"])
        self.assertEqual(data["context"]["skipped"],screen["skipped"])
        self.assertEqual(set(data["rows"]),set(screen["rows"]))
        self.assertEqual(data["summary"]["decisions"],{"candidate":40,"observed":3,"visit-count":2})
        for name,before in screen["rows"].items():
            self.assertEqual(data["context"]["sources"][name],before["source"])
            self.assertEqual(data["rows"][name]["decision"]=="candidate",before["decision"]=="candidate")
            if before["baseline"]=="clean":
                self.assertEqual(data["rows"][name]["sequence"],before["features"]["datestring"])

    def test_reject_unverified(self):
        root = Path(__file__).resolve().parent
        data = json.loads(gzip.decompress((root/"mac.json.gz").read_bytes()))
        row = next(r for r in data["rows"].values() if r["decision"]=="candidate")
        row["reference"]["output"] = digest(b"other")
        with self.assertRaises(ValueError):
            validate(data)


if __name__=="__main__":
    unittest.main()
