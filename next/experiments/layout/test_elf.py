#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Small ELF fixtures and a cross-check with the package in the lab3 record."""
import gzip
import json
from pathlib import Path
import re
import struct
import unittest

from compare_elf import compare, digest, sections

HERE=Path(__file__).resolve().parent
GENERATED=b"const unsigned char executable_checksum[16]={"
NAMES=b"\0.shstrtab\0.rodata\0.text\0"
IDENT=bytes(range(16))


def sample(token=IDENT,code=b"sample",extra=b""):
    marker=GENERATED+b",".join(hex(c).encode() for c in token)+b"};\n"
    head=bytearray(64)
    head[:6]=b"\x7fELF\x02\x01"
    struct.pack_into("<H",head,18,62)
    struct.pack_into("<Q",head,40,64)
    struct.pack_into("<3H",head,58,64,4,1)
    data=b""
    table=bytearray(64)
    for name,flags,body in [(b".shstrtab",0,NAMES),(b".rodata",2,b"const"+token+extra),(b".text",6,code)]:
        table+=struct.pack("<IIQQQQIIQQ",NAMES.index(name),1,flags,0,64*5+len(data),len(body),0,0,1,0)
        data+=body
    return bytes(head+table)+data,marker


class Sections(unittest.TestCase):
    def test_differences(self):
        a,x=sample()
        b,y=sample(bytes(reversed(IDENT)),b"sAmple")
        row=compare(a,b,x,y)
        self.assertFalse(row["id_equal"])
        self.assertEqual(row["sections"][".text"]["bytes"],1)
        self.assertTrue(row["sections"][".rodata"]["id_only"])
        self.assertEqual(row["sections"][".rodata"]["bytes"],16)
        b,y=sample(bytes(reversed(IDENT)),extra=b"other")
        self.assertFalse(compare(a,b,x,y)["sections"][".rodata"]["id_only"])

    def test_truncated(self):
        with self.assertRaises(ValueError):
            sections(sample()[0][:-1])

    def test_real(self):
        def read(path):
            return gzip.decompress((HERE/path).read_bytes())
        raw=read("results/repro.json.gz")
        d=json.loads(raw)
        q=json.loads(read("../../editor/results/rebuild.json.gz"))
        self.assertEqual(digest(raw),"06c1d8b2b8ee222ba7d220c984ef8381eb75ff6dd19d9baa1dc9d0b25e5e4e6f")
        self.assertEqual(d["script"],digest((HERE/"compare_elf.py").read_bytes()))
        self.assertEqual(d["format"],1)
        stages=d["pairs"]
        self.assertEqual(set(stages),{"native","combined","bolt","package"})
        self.assertEqual(stages["bolt"],stages["package"])
        meta=json.loads((HERE/"results/identity.json").read_text())
        for which,key,before in [("left","original",meta["before"]),("right","rebuilt",q["before_bolt"])]:
            self.assertEqual(stages["combined"][which],before)
            self.assertEqual(stages["package"][which],q[key]["cc1plus"])
            self.assertEqual(stages["package"]["sections"][".text"][which],q[key]["text"])
        for name,stage in stages.items():
            changed=[]
            for label,value in stage["sections"].items():
                self.assertRegex(label,r"^\.[a-zA-Z0-9_.-]+$")
                for field in ("left","right"):
                    self.assertTrue(re.fullmatch("[a-f0-9]{64}",value[field]))
                a,b=value["sizes"]
                if value["left"]!=value["right"]:
                    changed.append(label)
                    if a==b:
                        self.assertTrue(0<value["bytes"]<=a)
                else:
                    self.assertEqual(a,b)
                    self.assertNotIn("bytes",value)
                if value.get("id_only"):
                    self.assertEqual(label,".rodata")
                    self.assertTrue(value["located"] and not stage["id_equal"] and value["bytes"]<=16)
            print(name,len(stage["sections"]),"allocated sections. Differences:",changed)


if __name__=="__main__":
    unittest.main()
