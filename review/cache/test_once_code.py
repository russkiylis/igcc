#!/usr/bin/env python3
"""Offline regressions for ELF pairing, compiler/cache auditing and artifact retention."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import shutil
from struct import pack
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import once_code as code
import once_elf as elf


A = ("alpha", b"AAAA", "external_a")
B = ("beta", b"BBBB", "external_b")


def fixture(parts=(A, B), machine=62, addends=(-4,), kind=4, pad=b"", binding=1):
    """Tiny ET_REL, repeated section names. Payload is synthetic, never executed."""
    names = bytearray(b"\0")

    def string(name):
        start = len(names)
        names.extend(name.encode()+b"\0")
        return start

    # Indices 1 and 2 hold strings and symbols. Each following pair is a
    # .text.shared payload and its relocation table. Reordering also changes
    # symbol indices, so comparisons of raw r_info fields would fail.
    strings, symbols = string(".strtab"), string(".symtab")
    syms = bytes(24)
    sections = []
    for i, (label, body, target) in enumerate(parts):
        index = 3+2*i
        syms += pack("<IBBHQQ", string(label), binding*16+2, 0, index, len(pad), len(body))
        syms += pack("<IBBHQQ", string(target), 16, 0, 0, 0, 0)
        reloc = b"".join(pack("<QQq", len(pad), ((2*i+2)<<32)|kind, n) for n in addends)
        sections.extend([(string(".text.shared"), 1, 6, pad+body, 0, 0, 0),
                         (string(".rela.text.shared"), 4, 0, reloc, 2, index, 24)])
    sections[:0] = [(strings, 3, 0, bytes(names), 0, 0, 0), (symbols, 2, 0, syms, 1, 1, 24)]
    headers, data = bytes(64), b""
    for name, section_type, flags, payload, link, info, size in sections:
        data += bytes(-len(data) % 8)
        headers += pack("<IIQQQQIIQQ", name, section_type, flags, 0, 64+len(data),
                        len(payload), link, info, 1, size)
        data += payload
    data += bytes(-len(data) % 8)
    return (pack("<16sHHIQQQIHHHHHH", b"\x7fELF\x02\x01\x01", 1, machine, 1, 0,
                 0, 64+len(data), 0, 64, 0, 0, 64, len(sections)+1, 1)+data+headers)


def different(result):
    return {k for k, v in result["changes"].items() if v["left_only"] or v["right_only"]}


class Pairing(unittest.TestCase):
    def test_reordering_sections_and_symbols(self):
        result = elf.compare(fixture(), fixture([B, A]))
        self.assertFalse(result["object_equal"])
        self.assertFalse(result["exec_sequence_equal"])
        self.assertEqual(different(result), set())
        self.assertEqual(result["left"]["exec_sections"], 2)
        self.assertEqual(result["left"]["ambiguous_references"], 0)

    def test_duplicate_name_multiplicity_and_ambiguity(self):
        repeated = ("", b"AAAA", "target")
        result = elf.compare(fixture([repeated]*2), fixture([repeated]))
        self.assertEqual(result["changes"]["exec_payloads"]["left_only"], 1)
        self.assertEqual(result["left"]["ambiguous_references"], 2)
        self.assertEqual(result["changed_unique_functions"], 0)

    def test_function_offset_and_content(self):
        shifted = elf.compare(fixture(), fixture(pad=b"PAD!"))
        self.assertIn("exec_payloads", different(shifted))
        self.assertIn("exec_symbols", different(shifted))
        self.assertNotIn("function_bytes", different(shifted))
        self.assertNotIn("function_relocations", different(shifted))
        altered = elf.compare(fixture(), fixture([B, ("alpha", b"AABA", "external_a")]))
        self.assertEqual(altered["changed_unique_functions"], 1)
        self.assertEqual(altered["first_differences"][0]["byte_offset"], 2)
        self.assertEqual(altered["first_differences"][0]["function"][0], "alpha")

    def test_relocations_and_bindings_are_not_bytes(self):
        for candidate in (fixture([("alpha", A[1], "other"), B]), fixture(addends=(-8,)), fixture(kind=3)):
            changes = different(elf.compare(fixture(), candidate))
            self.assertNotIn("exec_payloads", changes)
            self.assertNotIn("function_bytes", changes)
            self.assertIn("exec_relocations", changes)
            self.assertIn("function_relocations", changes)
        order = elf.compare(fixture(addends=(-1, -2)), fixture(addends=(-2, -1)))
        self.assertEqual(different(order), {"exec_relocation_order"})
        self.assertIn("exec_symbols", different(elf.compare(fixture(), fixture(binding=2))))

    def test_bad_input_and_cross_architecture(self):
        for raw in (b"not ELF", fixture()[:-5], fixture(machine=3), fixture(machine=183)):
            with self.assertRaises(ValueError):
                elf.compare(fixture(), raw)


def cachelog(once):
    return (f"[pid] Config: depend_mode = false\n[pid] Config: run_second_cpp = {str(not once).lower()}\n"
            "[pid] Executing /usr/bin/g++ -E /source/channel00007.cpp\n"
            "[pid] Executing: /usr/bin/g++ -c -o sample.o "
            + ("temporary.ii" if once else "/source/channel00007.cpp")+"\n[pid] Result: cache_miss\n")


def stats(active=True):
    return dict(zip(code.e.COUNTERS, (int(active), 0, 0)))


class Recording(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=code.e.HERE, prefix="test-once-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dest = self.root/"record"
        (self.root/"qcustomplot.h").touch()

    def test_cache_proof(self):
        self.assertFalse(code.audit_cache("none", "", stats(False))["miss"])
        self.assertFalse(code.audit_cache("cpp", cachelog(False), stats())["preprocessed_input"])
        self.assertTrue(code.audit_cache("once", cachelog(True), stats())["preprocessed_input"])
        for mode, log, counters in [
                ("none", cachelog(False), stats(False)),
                ("once", cachelog(True), stats(False)),
                ("once", cachelog(False), stats()),
                ("once", cachelog(True).replace(".ii", ".cpp"), stats()),
                ("cpp", cachelog(False).replace("depend_mode = false", "depend_mode = true"), stats()),
                ("cpp", cachelog(False).replace("cache_miss", "direct_cache_hit"), stats())]:
            with self.assertRaises(ValueError):
                code.audit_cache(mode, log, counters)

    @staticmethod
    def fake_prepare(tmp, plot, debug):
        return tmp, {}, ["ig++", "-c", "-o", code.CHANNEL, "-MF", code.CHANNEL+".d"], {"machine": "x86_64"}

    @staticmethod
    def fake_call(out, env, *tokens):
        if tokens[0] == "ig++":
            cached = env["IGCC_CACHE"] == "cpp"
            once = env.get("CCACHE_NOCPP2") == "1"
            if cached:
                Path(env["CCACHE_LOGFILE"]).write_text(cachelog(once))
            (out/code.CHANNEL).write_bytes(fixture(addends=(-8,)) if once else fixture())
            (out/(code.CHANNEL+".d")).write_text("out: cache-gain.hpp\n")
        elif tokens[0] == "objcopy":
            shutil.copyfile(*tokens[-2:])
        elif tokens[0] not in ("readelf", "objdump"):
            raise AssertionError(tokens)
        return ""

    def test_capture_replay_and_exit_status(self):
        cmd = ["run", str(self.dest), str(self.root)]
        with patch.object(code, "prepare", self.fake_prepare), patch.object(code, "call", self.fake_call), \
             patch.object(code.e, "stats", side_effect=lambda out, env: stats(env["IGCC_CACHE"] == "cpp")), \
             redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.assertEqual(code.main(cmd), 0)
            self.assertEqual(code.main(cmd), 1)  # never overwrite
            report = json.loads((self.dest/"report.json").read_bytes())
            self.assertTrue(report["control_ok"])
            for mode in code.MODES:
                for suffix in (".o", ".asm", ".elf", ".d"):
                    self.assertTrue((self.dest/(mode+suffix)).is_file())
            compare = ["compare", str(self.dest/"none.o"), str(self.dest/"once.o")]
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(code.main(compare), 0)
            self.assertEqual(json.loads(output.getvalue()), report["comparison"])
            self.assertEqual(code.main([*compare, "--require-identical-object"]), 3)

    def test_compiler_error_stops_capture(self):
        with patch.object(code, "prepare", self.fake_prepare), \
             patch.object(code, "call", side_effect=RuntimeError("compiler failed")), redirect_stderr(StringIO()):
            self.assertEqual(code.main(["run", str(self.dest), str(self.root)]), 1)
        self.assertFalse((self.dest/"report.json").exists())

    def test_bad_cpp_control_is_retained_but_fails(self):
        def failing_call(out, env, *tokens):
            output = self.fake_call(out, env, *tokens)
            if (tokens[0] == "ig++" and env["IGCC_CACHE"] == "cpp"
                    and "CCACHE_NOCPP2" not in env):
                (out/code.CHANNEL).write_bytes(fixture([B, A]))
            return output

        with patch.object(code, "prepare", self.fake_prepare), patch.object(code, "call", failing_call), \
             patch.object(code.e, "stats", side_effect=lambda out, env: stats(env["IGCC_CACHE"] == "cpp")), \
             redirect_stderr(StringIO()):
            self.assertEqual(code.main(["run", str(self.dest), str(self.root)]), 1)
        report = json.loads((self.dest/"report.json").read_bytes())
        self.assertFalse(report["control_ok"])
        self.assertIn("object", report["differences"]["cpp"])
        self.assertEqual((self.dest/"cpp.o").read_bytes(), fixture([B, A]))

    def test_compare_cli_rejects_invalid_input_and_accepts_identity(self):
        path = self.root/"a.o"
        args = ["compare", str(path), str(path), "--require-identical-object"]
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            path.write_bytes(b"not ELF")
            self.assertEqual(code.main(args), 1)
            path.write_bytes(fixture())
            self.assertEqual(code.main(args), 0)
            with self.assertRaises(SystemExit) as exc:
                code.main([*args, "--limit", "-1"])
            self.assertEqual(exc.exception.code, 2)

    @unittest.skipUnless(shutil.which("clang"), "optional Clang cross-target check")
    def test_real_elf_on_both_targets(self):
        # No SDK, headers, linker or target runtime needed.
        env = os.environ | {"TMPDIR": str(self.root), "HOME": str(self.root)}
        targets = subprocess.check_output(["clang", "-print-targets"], env=env, text=True)
        if "aarch64" not in targets or "x86-64" not in targets:
            self.skipTest("Clang lacks one of the two targets")

        def build(arch, add=7, name="callee_a", debug=False):
            text = f"""extern "C" int {name}(int);
template<class T> T inc(T n) {{ return n + {add}; }}
extern "C" int outer(int n) {{ return {name}(inc(n)); }}
"""
            subprocess.run(["clang", "-target", arch+"-linux-gnu", "-x", "c++", "-O0",
                            "-g" if debug else "-g0", "-ffunction-sections", "-c", "-o", "unit.o", "-"],
                           cwd=self.root, env=env, check=True, input=text, text=True)
            return (self.root/"unit.o").read_bytes()

        for arch in ("aarch64", "x86_64"):
            with self.subTest(arch=arch):
                raw = build(arch)
                self.assertTrue(elf.Object(raw).groups)
                add = elf.compare(raw, build(arch, add=8))
                self.assertEqual(add["machine"], arch)
                self.assertEqual(add["changed_unique_functions"], 1)
                target = elf.compare(raw, build(arch, name="callee_b"))
                self.assertNotIn("exec_payloads", different(target))
                self.assertIn("function_relocations", different(target))
                debug = elf.compare(raw, build(arch, debug=True))
                self.assertFalse(debug["object_equal"])
                self.assertNotIn("function_bytes", different(debug))
                self.assertNotIn("exec_relocations", different(debug))


if __name__ == "__main__":
    unittest.main()
