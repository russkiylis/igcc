#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import os
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase,main

from time_subst import HERE,SPEC
from replace import generate


class Substitution(TestCase):
    def test_helper(self):
        with TemporaryDirectory() as d:
            exe=Path(d)/"argument"
            subprocess.run(["c++","-std=c++17","-O2","-Wall","-Wextra","-Werror",
                            HERE/"exercise.cc","-o",exe],check=True)
            for mode in (*SPEC.sides,"count"):
                result=subprocess.run([exe],check=True,env=dict(os.environ,IGCC_EXPERIMENT_SUBST=mode),
                                      capture_output=True,timeout=6)
                self.assertFalse(result.stdout)
                if mode=="count":
                    c,rest=SPEC.counters(result.stderr)
                    self.assertFalse(rest)
                    self.assertEqual((c["flat"],c["nested"],sum(c.values())),(2,2,4))
                else:
                    self.assertFalse(result.stderr)

    def test_version(self):
        with self.assertRaises(ValueError):
            generate(b"tree tsubst() {}")


if __name__=="__main__":
    main()
