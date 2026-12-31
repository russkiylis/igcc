# SPDX-License-Identifier: GPL-3.0-or-later
"""Identical files can accompany different compiler diagnostics."""
from contextlib import chdir
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


@unittest.skipUnless(shutil.which("c++"),"C++ compiler unavailable")
class Diagnostics(unittest.TestCase):
    def test_warning_or_failure_from_an_assembler_include(self):
        with TemporaryDirectory() as tmp,chdir(tmp):
            source = Path("unit.cpp")
            source.write_text(r'__asm__(".incl" "ude \"extra.s\"");'+"\n")
            self.assertNotIn(b".include ",source.read_bytes())
            flags = ["-target","x86_64-linux-gnu"] if sys.platform=="darwin" else []
            command = ["c++",*flags,"-std=gnu++20","-nostdinc","-O0","-g","-fPIC",
                       "-frandom-seed=sample","-MD","-MF","unit.d","-c",source,"-o","unit.o"]

            def compile_with(text):
                for name in ("unit.o","unit.d"):
                    Path(name).unlink(missing_ok=True)
                Path("extra.s").write_text(text)
                run = subprocess.run(command,capture_output=True,timeout=20,
                                     env=dict(PATH=os.environ["PATH"],LC_ALL="C",TMPDIR=str(Path.cwd())))
                obj = Path("unit.o").read_bytes() if run.returncode==0 else None
                return run.returncode,run.stderr,obj,Path("unit.d").read_bytes()

            first = compile_with(".byte 1\n")
            warning = compile_with('.byte 1\n.warning "extra message"\n')
            error = compile_with('.error "stop assembly"\n')
            self.assertEqual(first[:2],(0,b""))
            self.assertEqual(warning[0],0)
            self.assertIn(b"extra message",warning[1])
            self.assertEqual(warning[2:],first[2:])
            self.assertNotIn(b"extra.s",first[3])
            self.assertNotEqual(error[0],0)
            self.assertIn(b"stop assembly",error[1])
            self.assertEqual(error[3],first[3])


if __name__=="__main__":
    unittest.main()
