#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase,main
from pathlib import Path

from case import CASES,sources,edits,safe


class Usage(TestCase):
    def test_result(self):
        with TemporaryDirectory() as temp:
            root=Path(temp)
            for kind in CASES:
                pair=sources(kind)
                x,=edits(*pair)
                self.assertEqual((x.kind,x.before,x.after),("compare",b"<=",b"<"))
                for raw,expected in zip(pair,(27,13),strict=True):
                    (root/"allow.cpp").write_bytes(raw)
                    subprocess.run(["c++","-std=c++17","-O0","-g0","allow.cpp","-o","check"],
                                   cwd=root,check=True,timeout=20)
                    p=subprocess.run([root/"check"],capture_output=True,cwd=root,timeout=6)
                    self.assertEqual((p.returncode,p.stdout,p.stderr),(expected,b"",b""))

    def test_guard_order(self):
        text=safe().decode()
        self.assertLess(text.index("DECL_DECLARED_CONSTEXPR_P(observing)"),
                        text.index("walk_tree_without_duplicates("))
        self.assertIn("DECL_IMMEDIATE_FUNCTION_P(observing)",text)


if __name__=="__main__":
    main()
