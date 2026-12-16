#!/usr/bin/env python3
"""Offline regression tests for exact ELF restoration and independent readelf output."""
import json
import os
from pathlib import Path
import unittest

import once_dwarf as dwarf
from once_elf import HEADER, SECTION, SYMBOL, RELA, digest
import once_readelf


HERE = Path(__file__).resolve().parent
DATA = HERE/"data"
HOSTS = ("amd64", "amd64-i3", "arm64")
TEXT_SHA = {
    "amd64": "95105ee3e3c869acac97814d3410c1070669ab23d5a34a111a6a439b994c1542",
    "amd64-i3": "da6cfe4b57664ac7f4ddd6056be40f914256b96f55e2ab54153b847a923b96ad",
    "arm64": "cff4f15d3739a422b747238b8072988d49b6cdc53bb76d16a28d391049ca3db7",
}


def fixture(machine, partial, wrong_target=False):
    """ELF64 with two identical non-producer strings at distinct offsets."""
    producer = b"GNU C++20 14.2.0 -g"+(dwarf.OPTION if partial else b"")+dwarf.LAST+b"\0"
    if partial:
        strings = producer+b"x\0x\0"
        refs = [len(producer), len(producer)+2, 0]
    else:
        strings = b"x\0x\0"+producer
        refs = [0, 2, 4]
    if wrong_target:
        refs[0] = refs[1]  # same text, wrong string identity
    typ = 10 if machine == 62 else 258
    relocs = b"".join(RELA.pack(i*4, (1 << 32) | typ, addend) for i, addend in enumerate(refs))
    names = b"\0.strtab\0.symtab\0.text\0.debug_info\0.debug_str\0.debug_line_str\0.rela.debug_info\0"
    sections = [
        (b".strtab", 3, 0, names, 0, 0, 1, 0),
        (b".symtab", 2, 0, bytes(SYMBOL.size)+SYMBOL.pack(0, 3, 0, 5, 0, 0), 1, 2, 8, SYMBOL.size),
        (b".text", 1, 6, b"CODE", 0, 0, 4, 0),
        (b".debug_info", 1, 0, bytes(12), 0, 0, 1, 0),
        (b".debug_str", 1, 0, strings, 0, 0, 1, 0),
        (b".debug_line_str", 1, 0, b"probe.cpp\0", 0, 0, 1, 0),
        (b".rela.debug_info", 4, 0, relocs, 2, 4, 8, RELA.size),
    ]
    table, body = bytes(SECTION.size), b""
    for name, kind, flags, data, link, info, align, size in sections:
        body += bytes(-len(body) % align)
        table += SECTION.pack(names.index(name+b"\0"), kind, flags, 0, HEADER.size+len(body),
                              len(data), link, info, align, size)
        body += data
    return HEADER.pack(b"\x7fELF\x02\x01\x01", 1, machine, 1, 0, 0, HEADER.size+len(body),
                       0, HEADER.size, 0, 0, SECTION.size, len(sections)+1, 1)+body+table


class Debug(unittest.TestCase):
    def test_strict_relocation_and_section_checks(self):
        for machine in (62, 183):
            direct, partial = fixture(machine, False), fixture(machine, True)
            facts = dwarf.compare_files(direct, partial)
            self.assertEqual(facts["restored_sha256"], digest(direct))
            self.assertEqual(facts["relocations"]["shifted"], 3)
            with self.assertRaisesRegex(ValueError, "unexplained relocation"):
                dwarf.compare_files(direct, fixture(machine, True, wrong_target=True))
            for original, mutated in ((b"CODE", b"C0DE"), (b"probe.cpp", b"probe.cxx"),
                                      (b"14.2.0", b"14.2.1"), (b"x\0x\0", b"x\0z\0")):
                with self.assertRaises(ValueError):
                    dwarf.compare_files(direct, partial.replace(original, mutated, 1))
            # Even an unreferenced non-zero byte in a gap must not be masked.
            obj = dwarf.Object(partial)
            mutated = bytearray(partial)
            start = obj.sections[1].offset+obj.sections[1].size
            self.assertLess(start, obj.sections[2].offset)
            mutated[start] = 1
            with self.assertRaisesRegex(ValueError, "nonzero gap"):
                dwarf.compare_files(direct, bytes(mutated))

    def test_readelf_masks_only_specific_fields(self):
        producer = b" <12> DW_AT_producer : (indirect string, offset: 0x123): GNU C++20 -g\n"
        changed = producer.replace(b"0x123", b"0x456").replace(b"-g", b"-g -fdirectives-only")
        line = b" <24> DW_AT_name : (indirect line string, offset: 0x5): a.cpp\n"
        base = once_readelf.summarize([producer, line])
        other = once_readelf.summarize([changed, line])
        self.assertEqual(base["normalized"], other["normalized"])
        self.assertNotEqual(base["adjusted"], other["adjusted"])
        self.assertEqual(other["switches"], 1)
        self.assertEqual(other["offsets"], 1)
        for mutation in (line.replace(b"0x5", b"0x6"), line.replace(b"24", b"25"),
                         line.replace(b"a.cpp", b"a.cpp -fdirectives-only")):
            self.assertNotEqual(base["normalized"], once_readelf.summarize([changed, mutation])["normalized"])
        with self.assertRaises(ValueError):
            once_readelf.summarize([line])

    def test_archived_results(self):
        for host in HOSTS:
            with self.subTest(host=host):
                raw = (DATA/("once-partial-"+host+".json")).read_bytes()
                group = json.loads(raw)["runs"]["g"]
                obj = group["modes"]["direct"]["object"]
                facts = json.loads((DATA/("once-dwarf-"+host+".json")).read_bytes())
                self.assertEqual(facts["report_sha256"], digest(raw))
                self.assertEqual(facts["restored_sha256"], obj)
                self.assertEqual(facts["machine"], json.loads(raw)["machine"])
                arm = host == "arm64"
                self.assertEqual(facts["sections"], 887 if arm else 866)
                self.assertEqual(facts["moved_section_offsets"], 228 if arm else 223)
                self.assertEqual(facts["bytes"][1]-facts["bytes"][0], 24 if arm else 16)
                self.assertEqual(facts["padding"], [30, 36] if arm else [137, 135])
                strings = facts["strings"]
                self.assertEqual(strings["count"], 15961 if arm else 15832)
                for key in ("section_bytes", "producer_length"):
                    self.assertEqual(strings[key][1]-strings[key][0], len(dwarf.OPTION))
                rel = facts["relocations"]
                self.assertEqual(rel["references"], 25355 if arm else 25083)
                self.assertEqual(rel["shifted"], 14782 if arm else 13250)
                self.assertEqual(rel["references"], sum(rel["shifts"].values()))
                self.assertEqual(rel["shifted"], rel["references"]-rel["shifts"]["0"])
                self.assertEqual(group["comparisons"]["partial"]["changes"],
                                 dict(other_relocations=[rel["shifted"]]*2))
                x, y = strings["producer_offset"]
                self.assertEqual(rel["shifts"][str(y-x)], 1)
                self.assertEqual(set(map(int, rel["shifts"])), {0, 18, strings["producer_length"][1]+1, y-x})

    def test_archived_readelf(self):
        self.assertEqual(set(TEXT_SHA), set(HOSTS))
        for host, sha in TEXT_SHA.items():
            raw = (DATA/("once-readelf-"+host+".json")).read_bytes()
            self.assertEqual(digest(raw), sha)
            self.assertNotRegex(raw, rb"[/\\@]|(?:\d+\.){3}\d+")
            report = json.loads(raw)
            self.assertEqual(report["schema"], "igcc-ordered-dwarf-1")
            self.assertEqual(report["script"], digest((HERE/"once_readelf.py").read_bytes()))
            records = report["records"]
            self.assertEqual(set(records), {"direct", "partial", "cache_partial"})
            self.assertEqual(records["partial"], records["cache_partial"])
            self.assertEqual(len({r["normalized"] for r in records.values()}), 1)
            self.assertEqual(len({r["adjusted"] for r in records.values()}), 2)
            self.assertEqual(len({r["raw"] for r in records.values()}), 2)
            modes = json.loads((DATA/("once-partial-"+host+".json")).read_bytes())["runs"]["g"]["modes"]
            stats = json.loads((DATA/("once-dwarf-"+host+".json")).read_bytes())
            self.assertEqual(report["machine"], stats["machine"])
            for name, r in records.items():
                self.assertEqual(r["object"], modes[name]["object"])
                self.assertEqual(r["rows"], 214452 if host == "arm64" else 212426)
                self.assertEqual(r["offsets"], stats["relocations"]["references"])
                self.assertEqual(r["switches"], int(name != "direct"))
                self.assertEqual(r["producers"], 1)

    def test_private_objects_when_requested(self):
        if "ONCE_PRIVATE_PARTIAL" not in os.environ:
            self.skipTest("set ONCE_PRIVATE_PARTIAL to a private partial041 folder")
        root = Path(os.environ["ONCE_PRIVATE_PARTIAL"])
        result = dwarf.verify(root)
        self.assertIn(result, [json.loads((DATA/("once-dwarf-"+host+".json")).read_bytes()) for host in HOSTS])
        direct = (root/"g/direct.o").read_bytes()
        partial = (root/"g/partial.o").read_bytes()
        obj = dwarf.Object(partial)
        changed = bytearray(partial)
        changed[obj.sections[dwarf.section(obj, ".debug_info")].offset] ^= 1
        with self.assertRaisesRegex(ValueError, "unexplained bytes"):
            dwarf.compare_files(direct, bytes(changed))


if __name__ == "__main__":
    unittest.main()
