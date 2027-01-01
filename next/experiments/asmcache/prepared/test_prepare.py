# SPDX-License-Identifier: GPL-3.0-or-later
"""Local structure and rejection tests. Native GCC proof needs the private x86-64 run."""
from pathlib import Path
from shutil import which
from subprocess import run
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch

import prepare as p
from boundary import FRAME
from driver import Job


def specimen():
    """Three expand frames, one shared pool user entering in .text."""
    t = p.s.trace
    rows = [
        (5, 14, 100, t.NA, 0, 0), (6, 14, 100, t.NA, 0, 0),
        (5, 11, 104, t.NA, 0, 0), (6, 11, 104, t.NA, 0, 0),
        (4, 32, 102, t.NA, 0, 1), (13, 32, 102, t.NA, 0, 1),
        (5, 32, 102, t.NA, 1, 0), (6, 32, 102, t.NA, 1, 0),
        (17, t.NA, t.NA, t.NA, 1, 0), (12, t.NA, t.NA, t.NA, 0, 0),
        (18, t.NA, t.NA, t.NA, 1, 0),
    ]
    footer = t.END, len(rows), 1, t.checksum(rows), 0, 0
    trace = b"".join(t.ROW.pack(*r) for r in [t.HEAD, *rows, footer])
    assembly, state = b"\t.text\n", b""
    for i, frame in enumerate((b"f:\n", b"g:\n", b"\t.align 4\nh:\n"), 1):
        a = len(assembly)
        assembly += frame
        state += FRAME.pack(1, 0, 1, i, a, len(assembly), i, i+1, 0, 1, 0, 0) + b"x"
    assembly += b".LC0:\n\t.long 7\n"
    return (state, assembly, b"span 1 1 1\ndone 3 0\n"), b"int f();\n", trace


class Planning(TestCase):
    def test_record_only(self):
        blobs, source, trace = specimen()
        first, keep, plan, info = p.derive(blobs, source, trace)
        self.assertEqual((first, keep), (0, {3}))
        self.assertEqual(info["frames"], 3)
        self.assertEqual(info["inherited"], 1)
        self.assertEqual(list(p.PAIR.iter_unpack(plan)), [(p.MAGIC, 3), (14, 0), (11, 0), (32, 2)])
        self.assertEqual(p.warm.window(first, keep, 1, 3), (1, {3}))
        with self.assertRaises(ValueError):
            p.warm.window(first, keep, 2, 3)

    def test_bad_trace_and_assembly(self):
        (state, assembly, events), source, trace = specimen()
        for blobs, log in [((state, assembly, events), trace[:-1]),
                           ((state, assembly, events), trace[:42]+b"\x12"+trace[43:]),
                           ((state, assembly.replace(b".LC0", b".LC9"), events), trace),
                           ((state[:-1], assembly, events), trace),
                           ((state, assembly, events.replace(b"3 0", b"2 0")), trace)]:
            with self.assertRaises(ValueError):
                p.derive(blobs, source, log)

    def test_bad_plan(self):
        for values in [([1, 2, 2], {3}, set()), ([1, 2, p.s.trace.NA], {2}, set()),
                       ([1, 2, 3], {3}, {1}), ([1, 2, 3], {2, 3}, {2}),
                       ([False, 2], {2}, set()), ([1, 2], {3}, set()),
                       ([1, 2], {1, 2}, set()), ([1, 2], set(), set())]:
            with self.assertRaises(ValueError):
                p.encode(*values)

    def test_image_does_not_embed_the_selection(self):
        cpp = p.generate()
        for marker in (b"igcc_read_plan(info->argv[1].value, through)",
                       b"if (action == 2) in_section = text_section;",
                       b"index_ == igcc_selection.size()", b"current_function_funcdef_no",
                       b"guard partial assembly", b"if (!replay) {", b"if (replay && (!rollback"):
            self.assertIn(marker, cpp)
        self.assertNotIn(b"switch (index_)", cpp)
        with patch.object(p.probe, "generate", return_value=cpp), self.assertRaises(ValueError):
            p.generate()

    def test_capture_runs_one_compiler_then_the_assembler(self):
        blobs, source, trace = specimen()
        calls = []
        ok = SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        with TemporaryDirectory() as folder:
            work = Path(folder).resolve()
            job = Job(work, work/"demo.cc", work, [], 0)
            job.source.write_bytes(source)

            def instrument(tool, log):
                def compiler(cmd, cwd):
                    calls.append("compiler")
                    self.assertEqual(cwd, work)
                    self.assertIn("-S", cmd)
                    self.assertIn(f"-fplugin-arg-delta-record={work}/record/state", cmd)
                    self.assertIn(f"-fplugin-arg-delta-events={work}/record/events", cmd)
                    (work/"record/state").write_bytes(blobs[0])
                    job.asm.write_bytes(blobs[1])
                    (work/"record/events").write_bytes(blobs[2])
                    log.write_bytes(trace)
                    job.dep.write_bytes(b"sample.o: demo.cc\n")
                    return ok
                return compiler

            def assembler(cmd, cwd):
                calls.append("assembler")
                self.assertEqual(cmd, [p.r.TOOL, "-c", job.asm, "-o", job.obj])
                job.obj.write_bytes(b"object")
                return ok

            with patch.object(p.s, "instrument", instrument), patch.object(p.r, "run", assembler):
                product, recorded, witness, _ = p.capture(job, work/"delta.so", "trace", work)
            self.assertEqual((recorded, witness), (blobs, trace))
            self.assertEqual(product.obj, b"object")
            self.assertEqual(calls, ["compiler", "assembler"])

    def test_existing_root_never_reused(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root/"sentinel").write_bytes(b"x")
            with self.assertRaises(FileExistsError):
                p.run(root, root, root, 1)
            self.assertEqual((root/"sentinel").read_bytes(), b"x")

    @skipUnless(which("c++"), "C++17 compiler required")
    def test_native_table(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root/"plan.cc").write_text("""
#include <cstdio>
#include <vector>
#include "selector.inc"
int main() {
    if (!igcc_read_plan("events", 1)) return 2;
    for (auto row : igcc_selection) printf("%u:%u ", row.number, row.action);
}
""")
            run(["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", p.HERE,
                 "plan.cc", "-o", "plan"], cwd=root, check=True, capture_output=True)

            def load(raw):
                (root/"events.plan").write_bytes(raw)
                return run([root/"plan"], cwd=root, capture_output=True)

            payload = p.encode([8, 4, 2, 6], {3, 4}, {2})
            good = load(payload)
            self.assertEqual((good.returncode, good.stdout), (0, b"8:0 4:0 2:2 6:1 "))
            invalid = [payload[:n] for n in range(len(payload))]
            invalid.extend([payload+b"\x00", payload[:4]+b"\xff"*4+payload[8:],
                            b"BAD!"+payload[4:], p.encode([8, 4, 2], {2}, set()),
                            p.encode([8, 4, 2], {1}, set())])
            for offset, value in ((8, 0xffffffff), (12, 2), (20, 1), (28, 3), (36, 2)):
                broken = bytearray(payload)
                broken[offset:offset+4] = value.to_bytes(4, "little")
                invalid.append(broken)
            for corrupt in invalid:
                self.assertEqual(load(corrupt).returncode, 2)
