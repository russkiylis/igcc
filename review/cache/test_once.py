#!/usr/bin/env python3
"""Replay the recorded once comparison without ccache, GCC or ELF tools."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import inspect_once as probe


HERE = Path(__file__).resolve().parent
CHANNEL = "channel00007.cpp.o"
MOC = "mocs_compilation.cpp.o"
MAIN = "main.cpp.o"


class OnceEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = (HERE/"data/once-arm64.json").read_bytes()
        cls.data = json.loads(cls.raw)

    def test_archive_and_inputs(self):
        self.assertEqual(sha256(self.raw).hexdigest(),
                         "3f8f191c1b577f5a8733cb540f0206984b2424e8f309cb2912ee0fcebc782362")
        self.assertFalse(any(token in self.raw for token in (b"/", b"@", b"\\")))
        self.assertEqual(self.data["machine"], "aarch64")
        self.assertEqual(self.data["script"], sha256((HERE/"inspect_once.py").read_bytes()).hexdigest())
        compiler = json.loads((HERE/"data/qt-arm64.json").read_bytes())["compiler"]
        # The probe records the generated source tree but not qcustomplot.h.
        compiler.pop("qcustomplot")
        self.assertEqual(self.data["compiler"], compiler)
        self.assertEqual(compiler["patch"], sha256((HERE/"cpp.patch").read_bytes()).hexdigest())
        with tempfile.TemporaryDirectory(prefix="once-check-") as tmp:
            case = probe.Case(Path(tmp)/"source", 11, 1)
            self.assertEqual(case.create(), self.data["initial"])

    def test_controls_and_diagnostics(self):
        self.assertEqual(set(self.data["units"]), {CHANNEL, MOC, MAIN})
        for unit, flags in self.data["units"].items():
            self.assertEqual(set(flags), {"normal", "no-record", "no-debug"})
            reference = flags["normal"]["none"]["dependencies"]
            for flag, modes in flags.items():
                with self.subTest(unit=unit, flag=flag):
                    self.assertEqual(set(modes), {"none", "cpp", "once"})
                    self.assertEqual(modes["none"], modes["cpp"])
                    self.assertEqual(modes["none"]["changed"], {})
                    self.assertEqual(modes["none"]["producer"], modes["once"]["producer"])
                    if flag == "normal":
                        self.assertIn("-g", modes["none"]["producer"].split())
                    elif flag == "no-record":
                        self.assertEqual(modes["none"]["producer"], "20 14.2.0")
                    for row in modes.values():
                        for key in ("object", "stripped", "dependencies", "diagnostic"):
                            self.assertRegex(row[key], r"^[0-9a-f]{64}$")
                        self.assertEqual(row["dependencies"], reference)
                        self.assertEqual(row["diagnostic"], sha256(b"").hexdigest())

    def test_once_differences(self):
        debug = dict(debug_abbrev=1, debug_info=1, debug_line=1)
        channel = dict(eh_frame=1, gcc_except_table=1, rela=4, symtab=1, text=7)
        full_debug = {
            CHANNEL: channel | debug | dict(debug_aranges=1, debug_rnglists=1, rela=6),
            MOC: debug | dict(rela=1),
            MAIN: debug | dict(rela=2),
        }
        mismatches = stripped_mismatches = 0
        for unit, flags in self.data["units"].items():
            for flag, modes in flags.items():
                with self.subTest(unit=unit, flag=flag):
                    expected = full_debug[unit]
                    if flag == "no-debug":
                        expected = channel if unit == CHANNEL else {}
                    base, once = modes["none"], modes["once"]
                    self.assertEqual(once["changed"], expected)
                    different = base["object"] != once["object"]
                    stripped = base["stripped"] != once["stripped"]
                    self.assertEqual(different, bool(expected))
                    self.assertEqual(stripped, unit == CHANNEL)
                    mismatches += different
                    stripped_mismatches += stripped
            for mode in ("none", "cpp", "once"):
                self.assertEqual(len({modes[mode]["stripped"] for modes in flags.values()}), 1)
        self.assertEqual((mismatches, stripped_mismatches), (7, 3))

    def test_section_indices_are_part_of_the_key(self):
        # Synthetic illustration of the reporting limit. Identical payloads
        # at different indices yield two unmatched keys in the text group.
        with tempfile.TemporaryDirectory(prefix="once-elf-") as tmp:
            obj = Path(tmp)/"sample.o"
            obj.write_bytes(b"same")
            samples = []
            for index in (2, 3):
                listing = f"  [ {index}] .text.fn PROGBITS 0000 000000 000004 00 AX 0 0 4"
                with patch.object(probe, "call", return_value=listing):
                    samples.append(probe.elf(obj.parent, {}, obj))
        self.assertEqual(list(samples[0].values()), list(samples[1].values()))
        self.assertEqual(set(samples[0]) ^ set(samples[1]), {"2 .text.fn", "3 .text.fn"})


if __name__ == "__main__":
    unittest.main()
