#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Construct small ELF64 relocatables in memory and exercise the actual writers."""
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import survey as s


def elf(symbol=None, *, dyn=False, extended=False, extra=None, code=b"", machine=62):
    # Each entry describes name, type, flags, contents, link, info, alignment, entry size.
    sections = [(".text", 1, 6, code, 0, 0, 1, 0),
                (".data", 1, 3, b"", 0, 0, 1, 0),
                (".bss", 8, 3, b"", 0, 0, 1, 0),
                (".note.GNU-stack", 1, 0, b"", 0, 0, 1, 0)]
    if symbol:
        sections.append((".strtab", 3, 0, b"\0" + symbol + b"\0", 0, 0, 1, 0))
        table = bytes(24) + struct.pack("<IBBHQQ", 1, 0x12, 0, 0xffff if extended else 1, 0, len(code))
        sections.append((".symtab", 2, 0, table, len(sections), 1, 8, 24))
        if extended:
            sections.append((".symtab_shndx", 18, 0, struct.pack("<II", 0, 1), len(sections), 0, 4, 4))
    if dyn:
        sections.append((".dynstr", 3, 2, b"\0", 0, 0, 1, 0))
        sections.append((".dynsym", 11, 2, bytes(24), len(sections), 1, 8, 24))
    if extra:
        sections.append((extra, 1, 0, b"", 0, 0, 1, 0))
    names = b"\0" + b"".join(sec[0].encode() + b"\0" for sec in sections) + b".shstrtab\0"
    sections.append((".shstrtab", 3, 0, names, 0, 0, 1, 0))
    data, headers = bytearray(64), bytearray(64)
    for name, kind, flags, body, link, info, align, stride in sections:
        data.extend(bytes(-len(data) % align))
        headers.extend(struct.pack("<IIQQQQIIQQ", names.index(name.encode() + b"\0"), kind, flags,
                                   0, len(data), len(body), link, info, align, stride))
        data.extend(body)
    data.extend(bytes(-len(data) % 8))
    struct.pack_into("<16sHHIQQQIHHHHHH", data, 0, b"\x7fELF\x02\x01\x01", 1, machine, 1,
                     0, 0, len(data), 0, 64, 0, 0, 64, len(sections) + 1, len(sections))
    return bytes(data + headers)


class Archives(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.patched = s.build(cls.root)
        cls.full = elf(b"entry", code=b"\xc3")

    def setUp(self):
        tmp = TemporaryDirectory(dir=self.root)
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def write(self, objects, why=None, variant="trial"):
        paths = []
        for i, data in enumerate(objects):
            path = self.folder / f"{i}_long_member_name.o"
            path.write_bytes(data)
            paths.append(path.name)
        target = self.folder / (variant + ".a")
        result = subprocess.run([self.root / variant, "--native", target.name, *paths],
                                cwd=self.folder, capture_output=True, timeout=10)
        if why:
            self.assertEqual(result.returncode, 125)
            self.assertEqual(result.stderr, b"igcc-archive: unsupported: " + why + b"\n")
            self.assertFalse(target.exists())
            return
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        entries = list(s.members(target.read_bytes()))
        rows = [e for e in entries if e[0] not in ("/", "//")]
        self.assertEqual([name for name, _, _ in rows], paths)
        self.assertEqual([body for _, _, body in rows], objects)
        return s.index(entries[0][2]), [pos for _, pos, _ in rows]

    def test_no_index(self):
        self.write([elf(), elf()], b"no public definitions")

    def test_mixed_order_and_offsets(self):
        items = [elf(), self.full, elf(), elf(b"second"), elf()]
        self.write(items, b"symbol table", "base")
        index, offsets = self.write(items)
        self.assertEqual(index, [(offsets[1], b"entry"), (offsets[3], b"second")])

    def test_ordinary_unchanged(self):
        self.write([self.full], variant="base")
        self.write([self.full])
        self.assertEqual((self.folder / "base.a").read_bytes(), (self.folder / "trial.a").read_bytes())

    def test_other_symbol_formats(self):
        for obj in (elf(dyn=True), elf(b"entry", dyn=True), elf(b"entry", extended=True)):
            self.write([self.full, obj], b"other symbol table")

    def test_lto_markers(self):
        for name in (".gnu.lto_.opts", ".llvm.lto", ".llvmbc"):
            with self.subTest(marker=name):
                self.write([self.full, elf(extra=name)], b"plugin object")

    def test_no_table_is_not_enough(self):
        self.write([self.full, elf(code=b"\xc3")], b"empty section")
        self.write([self.full, elf(extra=".custom")], b"other section")
        self.write([self.full, elf(machine=183)], b"unsupported or mixed machine")

    def test_gnu_when_available(self):
        ar = Path("/usr/bin/ar")
        if not ar.is_file() or b"GNU ar" not in subprocess.run(
                [ar, "--version"], cwd=self.folder, capture_output=True, timeout=10).stdout:
            self.skipTest("GNU /usr/bin/ar required to execute fallback")
        for i, objects in enumerate(([elf(), elf()], [elf(), self.full, elf()])):
            names = []
            for j, obj in enumerate(objects):
                p = self.folder / f"{j}.o"
                p.write_bytes(obj)
                names.append(p.name)
            target = self.folder / f"actual{i}.a"
            reference = self.folder / f"gnu{i}.a"
            subprocess.run([ar, "qcsD", reference.name, *names], cwd=self.folder, check=True, timeout=10)
            cmd = subprocess.run([self.root / "trial", target.name, *names], cwd=self.folder,
                                 capture_output=True, check=True, timeout=10)
            self.assertEqual(b"using GNU ar" in cmd.stderr, i == 0)
            self.assertEqual(target.read_bytes(), reference.read_bytes())

    def test_evidence(self):
        data = s.report()
        s.check(data)
        self.assertEqual(self.patched, data["patched"])
        self.assertEqual(data["summary"], dict(archives=37, baseline=17, objects=3960,
                         missing=311, symbols=66780, long_names=2191, size=73849360))
        rows = data["archives"]
        for package, libs in rows.items():
            if package.startswith("igcc_"):
                self.assertEqual((libs["libstdc++.a"]["objects"], libs["libstdc++.a"]["missing"]),
                                 (199, 9))
        first = next(iter(next(iter(rows.values())).values()))
        first["trial"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "archive equality"):
            s.summary(rows)


if __name__ == "__main__":
    unittest.main()
