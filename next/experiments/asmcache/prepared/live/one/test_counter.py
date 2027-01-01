# SPDX-License-Identifier: GPL-3.0-or-later
"""A complete and ordered counter proof is mandatory before any skip."""
import os
from pathlib import Path
from shutil import which
from subprocess import run
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless

import combined as c
import counter
from boundary import FRAME


def specimen():
    t = c.p.s.trace
    none = t.NA
    rows = [(3, none, none, 201, 0, 0), (8, none, none, 201, 0, 0), (9, none, none, 201, 0, 0)]
    assembly = b".LC0:\n\t.long 5\n\t.text\n"
    state, positions = b"", b""
    frames = (b"f:\n", b"g:\n", b"h:\n.LEHB0:\n\tcall f\n.LEHE0:\n", b"\t.type j,@function\nj:\n")
    for i, frame in enumerate(frames, 1):
        fn, uid = i+10, i+100
        if i == 2:
            rows.append((7, fn, uid, 201, 1, 1))
        if i == 4:
            rows.extend(((4, fn, uid, none, 1, 1), (13, fn, uid, none, 1, 1)))
        for tag in (5, 6):
            rows.append((tag, fn, uid, none, 2 if i == 4 else 1, 0))
        start = len(assembly)
        assembly += frame
        state += FRAME.pack(1, 0, 1, i, start, len(assembly), i, i+1, 0, 0, 0, 0) + b"x"
        positions += c.p.PAIR.pack(fn, int(i == 3))
    rows.extend(((17, none, none, none, 2, 0), (12, none, none, none, 1, 0), (18, none, none, none, 2, 0)))
    footer = t.END, len(rows), 2, t.checksum(rows), 0, 0
    witness = b"".join(t.ROW.pack(*row) for row in (t.HEAD, *rows, footer))
    assembly += b".LC1:\n\t.long 6\n"
    return (state, assembly, b"span 1 1 1\ndone 4 0\n"), b"int f();\n", witness, positions


class Counters(TestCase):
    def test_reserve_first_dwarf_reference_per_target(self):
        first = b"\t.cfi_personality 0x9b,DW.ref.personality\n"
        bodies = (first, first, first+b"\t.long DW.ref.type_info-.\n",
                  b"\t.long DW.ref.type_info-.\n", b"\t.long .LDFCM9-.\n",
                  b"\t.long DW.ref.name?\n", b"\t.long DW.ref.name-.\n",
                  b"\t.long DW.ref.name-.\n", b"\t.long DW.ref.")
        text, index = b"", []
        for body in bodies:
            index.append((len(text), len(text)+len(body)))
            text += body
        base = SimpleNamespace(assembly=text, index=index)
        required = counter.indirect_origins(base, range(len(index), 0, -1))
        self.assertEqual(required, {1, 3, 5, 6, 7, 9})
        self.assertEqual(counter.indirect_origins(base, [2, 4]), {2, 4})

    def test_source_pin(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root/"gcc").mkdir()
            (root/"gcc/except.cc").write_bytes(b"unrelated")
            with self.assertRaises(ValueError):
                counter.render(root)
        if "IGCC_VARASM_SOURCE" in os.environ:
            self.assertIn(b"igcc_eh_counter_16", counter.render(Path(os.environ["IGCC_VARASM_SOURCE"])))

    def test_table(self):
        data = specimen()
        for read in (False, True):
            quick = counter.derive(*data, fast_scan=True, drop_reads=read)
            self.assertEqual(quick, counter.derive(*data, fast_scan=False, drop_reads=read))
            first, keep, plan, info = quick
            self.assertEqual(keep, {4} if read else {2, 4})
            self.assertEqual((first, info["eh_sites"], info["omitted_eh"]), (0, 1, 1))
            self.assertEqual(info.get("omitted_reads", 0), int(read))
            self.assertEqual(c.p.PAIR.unpack_from(plan), (counter.MAGIC, 4))
            self.assertEqual(list(counter.ROW.iter_unpack(plan[8:]))[2], (13, 1, 0))
        raw = data[-1]
        for location in range(len(raw)):
            bad = raw[:location]+bytes([raw[location]^1])+raw[location+1:]
            with self.assertRaises(ValueError):
                counter.derive(*data[:-1], bad, fast_scan=True, drop_reads=True)
        state, assembly, events = data[0]
        with self.assertRaises(ValueError):
            counter.derive((state, assembly.replace(b".LEHE0:", b".LEHE1:"), events),
                           *data[1:], fast_scan=True, drop_reads=False)

    @skipUnless(which("c++"), "C++17 compiler required")
    def test_native_guards(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            _, _, plan, _ = counter.derive(*specimen(), fast_scan=True, drop_reads=True)
            src = counter.generate(c.generate())
            (root/"counter-selector.inc").write_bytes(src[src.index(b"#if __BYTE_ORDER__"):src.index(
                b"// Before the parser checkpoint")])
            (root/"check.cc").write_text(r'''
#include <cstdio>
#include <climits>
#include <vector>
static bool cfun = true, current_function_decl = true, optimize, global_options;
static int call_site_base, mode;
constexpr int UI_DWARF2 = 1;
struct Target {
    int except_unwind_info(bool *) { return mode; }
} targetm_common;
#include "counter.inc"
#include "counter-selector.inc"
int main(int argc, char **) {
    if (argc != 1 && argc != 2) return 20;
    if (igcc_read_plan("events", 1) != (argc == 1)) return 1;
    if (argc == 2) return 0;
    if (igcc_selection.size() != 4 || igcc_selection[2].sites != 1) return 2;
    if (igcc_eh_counter_16(-1, 0) != -1) return 3;
    mode = UI_DWARF2;
    if (igcc_eh_counter_16(-1, 0) != 0 || igcc_eh_counter_16(-1, 1) != -1) return 4;
    if (igcc_eh_counter_16(1, 3) != -1 || igcc_eh_counter_16(0, 1u<<20) != -1) return 5;
    if (igcc_eh_counter_16(0, 3) != 3 || igcc_eh_counter_16(3, 7) != 10) return 6;
    if (igcc_eh_counter_16(3, 1) != -1 || call_site_base != 10) return 7;
    optimize = true;
    if (igcc_eh_counter_16(10, 3) != -1 || call_site_base != 10) return 8;
    optimize = false;
    call_site_base = INT_MAX;
    if (igcc_eh_counter_16(INT_MAX, 1) != -1 || call_site_base != INT_MAX) return 9;
    return 0;
}
''')
            command = ["c++", "-std=gnu++17", "-Werror", "-Wall", "-Wextra", "-I", c.HERE,
                       "check.cc", "-o", "check"]
            run(command, cwd=root, capture_output=True, check=True)
            (root/"events.plan").write_bytes(plan)
            run([root/"check"], cwd=root, capture_output=True, check=True)
            for bad in (plan[:-1], plan+b"?", b"\0\0\0\0"+plan[4:],
                        plan[:12]+(1<<20).to_bytes(4,"little")+plan[16:]):
                (root/"events.plan").write_bytes(bad)
                run([root/"check", "bad"], cwd=root, capture_output=True, check=True)
