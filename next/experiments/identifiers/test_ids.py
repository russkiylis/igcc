#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase,main

from replace import generate
from time_ids import HERE,SPEC


class Identifiers(TestCase):
    def test_recent(self):
        with TemporaryDirectory() as d:
            exe=Path(d)/"recent"
            subprocess.run(["c++","-std=c++17","-O2","-Wall","-Wextra","-Werror",
                            HERE/"exercise.cc","-o",exe],check=True)
            for mode in (*SPEC.sides,"count"):
                result=subprocess.run([exe],check=True,env=dict(os.environ,IGCC_EXPERIMENT_IDENTIFIERS=mode),
                                      capture_output=True,timeout=6)
                self.assertFalse(result.stdout)
                if mode=="count":
                    c,rest=SPEC.counters(result.stderr)
                    self.assertFalse(rest)
                    self.assertEqual(tuple(c.values()),(11,1,10,5,7,6,14,28,12,1,2))
                else:
                    self.assertFalse(result.stderr)

    def test_pinned_source(self):
        with self.assertRaises(ValueError):
            generate(b"// another version")


if __name__=="__main__":
    main()
