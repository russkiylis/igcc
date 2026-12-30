#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline regression checks for the package and the CMake/relink reports."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import BytesIO, StringIO
import json
from tarfile import TarInfo, open as open_tar
from unittest import TestCase, main

import verify as v


class Package(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=json.loads(v.RESULT.read_bytes())
        with redirect_stdout(StringIO()):
            v.verify(cls.report)

    def flaw(self,change):
        obj=deepcopy(self.report)
        change(obj)
        with self.assertRaises(ValueError),redirect_stdout(StringIO()):
            v.verify(obj)

    def test_rebuild(self):
        for asset in (v.DEB,v.SOURCE):
            self.flaw(lambda report:report["rebuilt"].update({asset:"0"*64}))

    def test_wrong_recipe(self):
        self.flaw(lambda d:d["package"]["source"].pop("compiler/experimental/archive.cc"))
        self.flaw(lambda d:d["scripts"].pop("prove.py"))

    def test_unexpected_files(self):
        self.flaw(lambda d:d["package"]["files"].update({"usr/bin/ar":"0"*64}))
        self.flaw(lambda d:d["package"]["files"].update({v.SHARE+"create":"0"*64}))
        self.flaw(lambda d:d["package"]["files"].update({v.BINPATH:"0"*64}))

    def test_tool_or_fallback_missing(self):
        self.flaw(lambda d:d["builds"].pop("gcc14"))
        self.flaw(lambda d:d["direct"].remove("lto"))
        self.flaw(lambda d:d["builds"]["igcc16"].pop("response"))

    def test_lost_edit(self):
        def repeat(d):
            for group in d["builds"]["gcc16"].values():
                group[1]=group[0]
        self.flaw(repeat)
        self.flaw(lambda d:d["builds"]["gcc14"]["strict"][2].update(lib="0"*64))
        self.flaw(lambda d:d["builds"]["gcc16"]["response"][1].update(app="0"*64))


class MemberNames(TestCase):
    def test_metadata(self):
        for names in (("../bin/foo",),("/foo",),("entry","./entry")):
            buf=BytesIO()
            with open_tar(fileobj=buf,mode="w:xz") as archive:
                for name in names:
                    item=TarInfo(name)
                    item.mtime=1798588800
                    item.size=1
                    archive.addfile(item,BytesIO(b"1"))
            with self.assertRaises(ValueError):
                v.members(buf.getvalue())


if __name__=="__main__":
    main()
