# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import chdir
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import probe_as as a


class AssemblerDependencies(unittest.TestCase):
    def test_plain_assembly_only(self):
        plain = b"unit.o: unit.s\n"
        self.assertTrue(a.no_extra_inputs(plain,capable=True))
        self.assertFalse(a.no_extra_inputs(plain,capable=False))
        self.assertFalse(a.no_extra_inputs(plain,capable=1))
        self.assertFalse(a.no_extra_inputs(b"unit.o: compiler_tmp.s\n",capable=True))

    def test_veto_extra_files_and_ambiguous_records(self):
        for raw in (b"",b"unit.o: unit.s",b"foreign.o: unit.s\n",b"unit.o: ../unit.s\n",
                    b"unit.o: unit.s data.bin\n",b"unit.o: data.bin unit.s\n",
                    b"unit.o: unit.s \\\n  header.inc\n",b"unit.o: unit.s\nsecond: file\n",
                    b"unit.o: unit.s #comment\n",b"unit.o: unit.s $(EXPAND)\n"):
            self.assertFalse(a.no_extra_inputs(raw,capable=True))

    def test_plain_shape_discloses_no_names(self):
        result = a.shape(b"unit.o: ./unit.s /private/amended.cpp\n")
        self.assertEqual((result["entries"],result["same_input"],result["source"]),(2,1,1))
        self.assertTrue(all(type(value) in (bool,int) for value in result.values()))
        self.assertNotIn("private",str(result))

    def test_compiler_temporary_is_not_a_wildcard(self):
        self.assertTrue(a.listed(b"unit.o: /tmp/example.s \\\n  user/side.inc\n",b"side.inc"))
        self.assertFalse(a.listed(b"unit.o: /tmp/example.s other_side.inc\n",b"side.inc"))

    @unittest.skipUnless(shutil.which("c++"),"C++ compiler unavailable")
    def test_hidden_assembler_input(self):
        with TemporaryDirectory() as tmp,chdir(tmp):
            src = Path("unit.cpp")
            src.write_text(r'__asm__(".inc" "bin \"payload.bin\"");'+"\n")
            self.assertNotIn(b".incbin",src.read_bytes())
            flags = ["-target","x86_64-linux-gnu"] if sys.platform=="darwin" else []
            results = []
            for payload in (b"first example",b"other example"):
                Path("payload.bin").write_bytes(payload)
                cmd = ["c++",*flags,"-std=gnu++20","-nostdinc","-g","-O0","-fPIC",
                       "-MD","-MF","unit.d","-c",src,"-o","unit.o"]
                result = subprocess.run(cmd,env=dict(PATH=os.environ["PATH"],LC_ALL="C"),capture_output=True)
                self.assertEqual(result.returncode,0)
                output = Path("unit.o").read_bytes()
                listing = Path("unit.d").read_bytes()
                self.assertIn(payload,output)
                results.append((output,listing))
            self.assertNotEqual(results[0][0],results[1][0])
            self.assertEqual(results[0][1],results[1][1])
            self.assertNotIn(b"payload.bin",results[0][1])


if __name__=="__main__":
    unittest.main()
