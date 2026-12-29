#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase,main

from time_foldmap import HERE,SPEC
import replace


class Slots(TestCase):
    def test_backing(self):
        with TemporaryDirectory() as tmp:
            exe=Path(tmp)/"exercise"
            subprocess.run(["c++","-std=c++17","-O2","-Wall","-Wextra","-Werror",HERE/"exercise.cc",
                            "-o",exe],check=True)
            for s in (*SPEC.sides,"count"):
                with self.subTest(s=s):
                    cmd=subprocess.run([exe],env=dict(os.environ,IGCC_EXPERIMENT_FOLDMAP=s),
                                       capture_output=True,check=True,timeout=10)
                    self.assertIn(b"recreation, wrap",cmd.stdout)
                    if s=="count":
                        observed,err=SPEC.counters(cmd.stderr)
                        self.assertFalse(err)
                        self.assertEqual((observed["created"],observed["cleared"]),(9,6))
                        self.assertLessEqual(observed["peak"],1024)
                        for metric in SPEC.names:
                            self.assertGreater(observed[metric],0,metric)
                    else:
                        self.assertFalse(cmd.stderr)

    def test_reject_source(self):
        for data in ("missing","repeated repeated"):
            with self.assertRaises(ValueError):
                replace.change(data,"repeated","new")


if __name__=="__main__":
    main()
