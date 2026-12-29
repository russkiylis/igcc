#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,main
from compare import NATIVE,options


class Paths(TestCase):
    def test_options(self):
        with TemporaryDirectory() as td:
            path=Path(td)
            root=path/NATIVE
            root.mkdir(parents=True)
            file=root/"checksum-options"
            def trial(prefix,cache=None,tail=b""):
                file.write_bytes(b"-O3 -fprofile-use="+prefix+b"/native/compiler.profdata "
                                 b"--thinlto-cache-dir="+(cache or prefix)+b"/native/thin-cache"+tail)
                return options(path)
            a,b=trial(b"/first"),trial(b"/much/deeper/second")
            self.assertNotEqual(a[0],b[0])
            self.assertEqual(a[1],b[1])
            self.assertNotEqual(a[1],trial(b"/first",tail=b" -O1")[1])
            with self.assertRaises(ValueError):
                trial(b"/first",b"/somewhere/else")
            with self.assertRaises(ValueError):
                trial(b"nonabsolute")


if __name__=="__main__":
    main()
