# SPDX-License-Identifier: GPL-3.0-or-later
"""All path changes take place between two independent, individually frozen passes."""
from contextlib import chdir
import errno
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from paths import observe,select


def snapshot(raw):
    return observe(raw,frozen=True)


class SelectionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        here = chdir(directory.name)
        here.__enter__()
        self.addCleanup(here.__exit__,None,None,None)
        self.root = Path.cwd()
        Path("inc").mkdir()
        Path("main.h").write_text("same\n")
        os.link("main.h","peer.h")

    def test_same_inode_different_canonical_name(self):
        link = Path("inc/public.h")
        link.symlink_to("../main.h")
        old = snapshot(b"inc/public.h")
        inode = link.stat().st_ino
        link.unlink()
        link.symlink_to("../peer.h")
        new = snapshot(b"inc/public.h")
        self.assertEqual(inode,link.stat().st_ino)
        self.assertEqual(old.spelling,new.spelling)
        self.assertEqual(old.canonical,bytes(self.root/"main.h"))
        self.assertEqual(new.canonical,bytes(self.root/"peer.h"))
        self.assertNotEqual(old,new)

    def test_same_realpath_different_link_chain(self):
        outer = Path("inc/wrapper.h")
        outer.symlink_to("../inner.h")
        inner = Path("inner.h")
        inner.symlink_to("main.h")
        before = snapshot(bytes(outer))
        inner.unlink()
        inner.symlink_to(self.root/"main.h")
        after = snapshot(bytes(outer))
        self.assertEqual(before.canonical,after.canonical)
        self.assertNotEqual(before,after)
        self.assertNotEqual(before.nodes,after.nodes)

    def test_parent_after_redirect(self):
        Path("deep/leaf").mkdir(parents=True)
        Path("deep/main.h").write_text("different\n")
        Path("inc/rebase").symlink_to("../deep/leaf")
        Path("inc/main.h").write_text("lexical result\n")
        name = b"inc/rebase/../main.h"
        actual = snapshot(name)
        self.assertEqual(actual.canonical,bytes(self.root/"deep/main.h"))
        self.assertNotEqual(actual.canonical,os.path.realpath(os.path.normpath(name)))

    def test_negative_prefix_and_errno(self):
        missing = snapshot(b"inc/absent/front.h")
        self.assertEqual(missing.error,errno.ENOENT)
        self.assertIsNone(missing.canonical)
        Path("inc/absent").mkdir()
        deeper = snapshot(missing.spelling)
        self.assertEqual(deeper.error,errno.ENOENT)
        self.assertNotEqual(deeper,missing)
        Path("inc/absent/front.h").touch()
        self.assertIsNone(snapshot(missing.spelling).error)
        self.assertEqual(snapshot(b"main.h/a").error,errno.ENOTDIR)
        self.assertEqual(snapshot(b"main.h/").error,errno.ENOTDIR)

    def test_broken_link_stays_missing(self):
        bad = Path("missing")
        bad.symlink_to("first")
        old = snapshot(b"missing/a")
        bad.unlink()
        bad.symlink_to("second")
        new = snapshot(b"missing/a")
        self.assertEqual(old.error,new.error)
        self.assertNotEqual(old,new)

    def test_do_not_merge_spellings_or_kinds(self):
        group = select([b"iabsent",b"habsent",b"pabsent"],[b"./main.h",b"main.h"],frozen=True)
        self.assertEqual(len(group),5)
        self.assertNotEqual(group[0],group[1])
        self.assertNotEqual(group[-1],group[-2])
        self.assertEqual(group[-1][1].canonical,group[-2][1].canonical)
        self.assertEqual(snapshot(b"inc//./../main.h").canonical,bytes(self.root/"main.h"))

    def test_wrong_role_or_missing_positive(self):
        for query in (b"imain.h",b"hinc",b"pmain.h",b"unknown"):
            with self.assertRaises(ValueError):
                select([query],[],frozen=True)
        with self.assertRaises(ValueError):
            select([],[b"missing"],frozen=True)

    def test_loop_or_ambiguous(self):
        Path("recur").symlink_to("recur")
        with self.assertRaises(OSError):
            snapshot(b"recur")
        for name in (b"//double",b"",b"path\0hidden",b"a"*4097):
            with self.assertRaises(ValueError):
                snapshot(name)
        with self.assertRaises(ValueError):
            observe(b"main.h")

    def test_names_do_not_certify_contents(self):
        before = snapshot(b"main.h")
        Path("main.h").write_text("changed bytes\n")
        self.assertEqual(snapshot(b"main.h"),before)


if __name__=="__main__":
    unittest.main()
