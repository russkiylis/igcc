#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the edge fixtures on a separate C++ compiler without a plugin."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase,main

from verify_arithmetic import MINIMA,edge,first,transform


class Edges(TestCase):
    def test_one_change(self):
        with TemporaryDirectory() as path:
            root=Path(path)
            source=root/"edge.cpp"
            output=root/"edge"
            for name,case in edge.TESTS.items():
                with self.subTest(name=name):
                    data=edge.program(case)
                    e,=[c for c in first.scan(data,{}) if c.line==11]
                    new=transform(data,e)
                    self.assertEqual(data.replace(b"i < count()",b"i <= count()"),new)
                    self.assertNotEqual(data,new)
                    status=[]
                    for body in (data,new):
                        source.write_bytes(body)
                        flags=[case[-1]] if case[-1] else []
                        subprocess.run(["c++","-std=c++20","-O0","-g0",*flags,source,"-o",output],
                                       check=True,timeout=30,capture_output=True)
                        r=subprocess.run([output],timeout=5,capture_output=True)
                        self.assertFalse(r.stdout or r.stderr)
                        status.append(r.returncode)
                    self.assertEqual(status,[27,27] if name in MINIMA else [13,27])


if __name__=="__main__":
    main()
