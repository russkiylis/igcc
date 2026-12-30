#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Releasing duplicates may not evict unique or promoted work."""
from threading import Lock
from types import SimpleNamespace
from unittest import TestCase,main

from trim import compact


class Lane:
    def __init__(self,index,owner,group=None,active=None):
        self.last=index
        self.busy=False
        self.group=group if group is not None else owner
        self.owner=owner
        self.parent=SimpleNamespace(active=active) if owner is not None else None
        self.closed=False

    def close(self):
        self.closed=True
        self.owner=self.group=self.parent=None


class Trim(TestCase):
    def test_isolation(self):
        lanes=[Lane(1,"group"),Lane(9,"group"),Lane(2,"group",active="b.cpp"),
               Lane(4,"group",active="c.cpp"),Lane(6,"other"),Lane(5,None),Lane(3,"group"),
               Lane(0,"file",("file",b"prefix")),Lane(7,"file",("file",b"prefix"))]
        slots=SimpleNamespace(lock=Lock(),all=lanes)
        self.assertEqual(compact(slots),2)
        self.assertEqual([v.last for v in lanes if v.closed],[1,3])
        self.assertEqual(compact(slots),0)
        self.assertEqual(lanes[2].parent.active,"b.cpp")

    def test_busy(self):
        lanes=[Lane(i,"group") for i in range(8)]
        slots=SimpleNamespace(lock=Lock(),all=lanes)
        lanes[-1].busy=True
        with self.assertRaises(RuntimeError):
            compact(slots)
        self.assertFalse(any(v.closed for v in lanes))
        lanes[-1].busy=False
        self.assertEqual(compact(slots),7)

    def test_flag(self):
        import trim_study as bench
        for n in (2,12):
            src=bench.recipe(n)
            compile(src,"builder.py","exec")
            self.assertEqual(src.count(b'cmd.append("--trim")'),1)
        s=bench.inject(bench.a.assemble.contents()["session.py"].decode())
        compile(s,"session.py","exec")
        self.assertEqual(s.count('if edit and opts.trim:'),1)
        self.assertLess(s.index("result = step("),s.index("compact(slots)"))
        self.assertLess(s.index("compact(slots)"),s.index("Enter to rebuild"))


if __name__=="__main__":
    main()
