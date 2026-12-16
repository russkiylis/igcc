"""Offline regressions for smoke.py, using archived Intel diagnostics."""
import json
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import smoke
else:
    import smoke


HERE = Path(__file__).resolve().parent
DATA = HERE/"data/intel"


def case(text):
    # The original logs used absolute paths. The smoke test uses a fixed basename.
    return dict(exit=1, object_created=False, stdout="",
                stderr=text.replace("/work/native/src/gcc/testsuite/g++.dg/cpp0x/", ""))


class Diagnostics(unittest.TestCase):
    def setUp(self):
        pair = json.loads((HERE.parent/"candidate/data/intel/cross032-diff.json").read_text())
        self.base = case(pair["upstream_crashes"][0][2][3]) | dict(cc1plus_sha256="stock")
        self.good = case((DATA/"stripped.log").read_text()) | dict(
            cc1plus_sha256="trial", stripped=True, bolt=False)

    def test_actual_named_frames(self):
        for data, count in ((self.base, 6), (self.good, 6), (case((DATA/"with-elf.log").read_text()), 9)):
            smoke.check_case(data)
            self.assertEqual(len(smoke.frames(data["stderr"])), count)
        # The symbol at the ICE site is absent from Debian's own frame list.
        self.assertNotIn("tsubst_pack_expansion", dict(smoke.frames(self.base["stderr"])).values())

    def test_no_frames_before_patch(self):
        with self.assertRaisesRegex(ValueError, "distinct named frames"):
            smoke.check_case(case((DATA/"original.log").read_text()))

    def test_expected_failure_only(self):
        for changes in (dict(exit=0), dict(exit=-11), dict(exit=4), dict(object_created=True),
                        dict(stdout="unrelated"), dict(stderr=self.good["stderr"].replace("13687", "13688")),
                        dict(stderr=self.good["stderr"].replace("15:27", "15:26")),
                        dict(stderr=self.good["stderr"].replace("Please include", "No")),
                        dict(stderr=self.good["stderr"] * 2)):
            with self.subTest(changes=list(changes)), self.assertRaises(ValueError):
                smoke.check_case(self.good | changes)

    def test_pseudo_frames(self):
        one = "0x1 tsubst_pack_expansion(int)\n\t???:0\n"
        caller = "0x2 c_parse_file()\n\t???:0\n"
        notice = "Please include the complete backtrace with any bug report.\n"
        for body in ("", one, one * 2, one + caller.replace("0x2", "0x1"),
                     one + caller.replace("0x2", "0x0"), one + "0x2 ???\n\t???:0\n",
                     one + "0x2 c_parse_file()\n", caller + "0x1 fancy_abort(int)\n\t???:0\n"):
            with self.subTest(body=body), self.assertRaises(ValueError):
                smoke.check_case(case(smoke.SITE + "\n" + body + notice))

    def test_candidate_identity_and_sections(self):
        self.assertFalse(smoke.errors_for(self.base, self.good, False, False))
        self.assertTrue(smoke.errors_for(self.base, self.good, False, True))
        self.assertFalse(smoke.errors_for(self.base, self.good | dict(bolt=True), False, True))
        self.assertTrue(smoke.errors_for(self.base, self.good | dict(cc1plus_sha256="stock"), False, False))
        self.assertTrue(smoke.errors_for(self.base, self.good | dict(stripped=False), False, False))
        self.assertFalse(smoke.errors_for(self.base, self.good | dict(stripped=False), True, False))
        self.assertTrue(smoke.errors_for(self.base | dict(exit=0), self.good, False, False))

    def test_wrong_source(self):
        with self.assertRaises(ValueError):
            smoke.check_source(b'// { dg-ice "tsubst_pack_expansion" }\n')

    def test_driver_routing(self):
        # Exercise run_case with a controlled driver transcript, without running an ICE locally.
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            exe = directory/"cc1plus"
            exe.write_bytes(b"test frontend")
            plan = CompletedProcess([], 0, "", f" {exe} -quiet {smoke.SOURCE}\n")
            ice = CompletedProcess([], 1, "", self.good["stderr"])
            for staged, sections in ((True, ".text .symtab"), (False, ".dynsym .note.bolt_info")):
                with patch.object(smoke.subprocess, "check_output", side_effect=[str(exe), sections]), \
                     patch.object(smoke.subprocess, "run", side_effect=[plan, ice]) as driver:
                    result = smoke.run_case(directory, "driver", exe, override=staged)
                self.assertEqual(result["bolt"], not staged)
                self.assertEqual(result["stripped"], not staged)
                self.assertEqual(len(result["named_frames"]), 6)
                self.assertEqual(driver.call_args.args[0], ["driver", *smoke.FLAGS])
                env = driver.call_args.kwargs["env"]
                self.assertEqual(env.get("COMPILER_PATH"), str(directory) if staged else None)
            plan.stderr = " /usr/libexec/gcc/other/cc1plus -quiet\n"
            with patch.object(smoke.subprocess, "check_output", return_value=str(exe)), \
                 patch.object(smoke.subprocess, "run", return_value=plan) as driver, \
                 self.assertRaisesRegex(ValueError, "another frontend"):
                smoke.run_case(directory, "driver", exe)
            driver.assert_called_once()


if __name__ == "__main__":
    unittest.main()
