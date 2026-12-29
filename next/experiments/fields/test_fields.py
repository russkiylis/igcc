#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import os
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase, main

from verify_fields import HERE, SPEC, generate, counts


class Fields(TestCase):
    def test_keys_and_in_place_update(self):
        with TemporaryDirectory() as name:
            exe=Path(name)/"lookup"
            subprocess.run(["c++","-std=c++17","-O2","-Wall","-Wextra","-Werror",
                            HERE/"exercise.cc","-o",exe],check=True)
            for side in (*SPEC.sides,"count"):
                p=subprocess.run([exe],env=dict(os.environ,IGCC_EXPERIMENT_FIELDS=side),
                                 check=True,capture_output=True)
                self.assertEqual(p.stdout,b"checked lookup and in-place mutation\n")
                if side=="count":
                    c,extra=SPEC.counters(p.stderr)
                    self.assertEqual((c["eligible"],c["hits"],c["unproven"]),(9,5,1))
                    # This one hit was deliberately invalidated while held.
                    with self.assertRaises(ValueError):
                        counts(c)
                    self.assertFalse(extra)
                else:
                    self.assertFalse(p.stderr)

    def test_reject_other_compiler(self):
        with self.assertRaises(ValueError):
            generate(b"modified tree.cc")


if __name__=="__main__":
    main()
