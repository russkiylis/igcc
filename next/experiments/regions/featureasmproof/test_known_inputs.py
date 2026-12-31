# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import chdir
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import known_inputs as k

CPP = b"unit.o: unit.cpp /inc/predef.h\n"
OBSERVED = b"unit.o: unit.s unit.cpp\n"


class Proof(unittest.TestCase):
    def test_require_fully_bound_inputs(self):
        self.assertTrue(k.known(OBSERVED,CPP,b"unit.s",verified=True))
        absolute = b"unit.o: "+bytes(Path.cwd()/"unit.cpp")+b" unit.s\n"
        self.assertTrue(k.known(absolute,CPP,b"unit.s",verified=True))
        self.assertFalse(k.known(OBSERVED,CPP,b"unit.s",verified=False))
        self.assertFalse(k.known(OBSERVED,b"unit.o: another.cpp\n",b"unit.s",verified=True))
        for dep in (b"unit.o: unit.s another.cpp\n",b"unit.o: path/unit.cpp unit.s\n",
                    b"unit.o: unit.cpp any.s\n",b"unit.o: unit.s unit.cpp x.bin\n",
                    b"unit.o: unit.s unit.cpp unit.cpp\n",b"unit.o: unit.s unit.s\n"):
            self.assertFalse(k.known(dep,CPP,b"unit.s",verified=True))

    def test_temporary_requires_exact_observation(self):
        dep = b"unit.o: /tmp/one.s unit.cpp\n"
        self.assertFalse(k.known(dep,CPP,b"unit.s",verified=True))
        self.assertFalse(k.known(dep,CPP,b"/tmp/two.s",verified=True))
        self.assertTrue(k.known(dep,CPP,b"/tmp/one.s",verified=True))

    def test_non_regular_or_shared(self):
        with TemporaryDirectory() as tmp,chdir(tmp):
            source = Path("unit.cpp")
            source.write_bytes(b"int i;\n")
            self.assertEqual(k.regular(source),source.read_bytes())
            Path("alias.cpp").symlink_to(source)
            with self.assertRaises(k.a.Failure):
                k.regular(Path("alias.cpp"))
            os.link(source,"hard")
            with self.assertRaises(k.a.Failure):
                k.regular(source)

    def test_private_shape(self):
        raw = ["--64","--gdwarf-5","--MD","captured.d","-o","unit.o","/private/name.s",
               "/private/other.s.inc","-I/home/sensitive","--unknown"]
        self.assertEqual(k.shape(raw),["64","d5","MD","dep","o","obj","abs_s","operand",
                                      "option","option"])
        self.assertEqual(len(k.shape(raw*3)),20)

    def test_debian_gcc16_layout(self):
        with TemporaryDirectory() as tmp,chdir(tmp),patch.dict(os.environ,TMPDIR=str(Path.cwd())):
            src = Path.cwd()/"cc1234.s"
            raw = b".text\n"
            src.write_bytes(raw)
            options = ["--gdwarf-5","--64","--MD","captured.d","-o","unit.o",str(src)]
            self.assertEqual(k.shape(options),["d5","64","MD","dep","o","obj","abs_s"])
            with patch.object(os,"execv") as run:
                k.observe_driver("/test/as",options)
                run.assert_called_once_with("/test/as",["/test/as",*options])
            self.assertEqual(json.loads(Path("capture.json").read_bytes()),
                             [str(src),sha256(raw).hexdigest()])
            for prefix in (["--gdwarf-5"],["--gdwarf-4","--64"],["--64","--gdwarf-5"],
                           ["--gdwarf-5","--64","--64"],["--gdwarf-5","--64","-I"]):
                with self.assertRaisesRegex(k.a.Failure,"unexpected-as-argv"):
                    k.observe_driver("unused",[*prefix,*options[2:]])

    def test_unexpected_assembler_invocation(self):
        for argv in ([],["third.s","--MD","captured.d","-o","unit.o","unit.s"],
                     ["--MD","other.d","-o","unit.o","unit.s"]):
            with self.assertRaises(k.a.Failure):
                k.observe_driver("unused",argv)


if __name__=="__main__":
    unittest.main()
