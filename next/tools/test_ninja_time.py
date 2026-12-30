# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
from random import Random
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
import unittest

import ninja_time as n

HEAD=b"# ninja log v6\n"
DATA=(b"1\t4\t0\tprivate/folder with spaces/secret.cpp\tc1\n"
      b"1\t4\t0\tgenerated.h\tc1\n"
      b"2\t5\t123\tsecret.o\tf1\n"
      b"4\t7\t125\tb.cpp.o\tf2\n"
      b"7\t10\t133\tsdk.a\tf4\n"
      b"11\t18\t145\tbin/test\tf5\n")


class Logs(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name)
        self.token=self.base/"stamp"
        (self.base/"build.ninja").touch()
        self.file=self.base/".ninja_log"

    def test_overlap(self):
        d=n.measure(n.edges(HEAD+DATA,programs=["bin/test"]))
        self.assertEqual(d["kinds"]["object"],dict(count=2,sum_ms=6,active_ms=5,alone_ms=3))
        self.assertEqual(d["kinds"]["other"]["count"],1)
        self.assertEqual(d["kinds"]["archive"]["alone_ms"],3)
        self.assertEqual(d["kinds"]["link"]["active_ms"],7)
        self.assertEqual((d["peak"],d["window_ms"],d["idle_ms"],d["mixed_ms"]),(2,18,2,2))
        for name in ("secret","bin/test","private","generated.h","f5"):
            self.assertNotIn(name,json.dumps(d)+n.show(d,"en")+n.show(d,"ru"))

    def test_first(self):
        n.mark(self.base,self.token)
        self.assertEqual(self.token.stat().st_mode&0o077,0)
        self.assertNotIn(str(self.base),self.token.read_text())
        self.assertEqual(n.edges(*n.tail(self.base,self.token)),[])
        self.file.write_bytes(HEAD+DATA)
        self.assertEqual(len(n.edges(*n.tail(self.base,self.token))),5)
        with self.assertRaises(FileExistsError):
            n.mark(self.base,self.token)

    def test_one_edit_after_clean(self):
        self.file.write_bytes(HEAD+DATA)
        n.mark(self.base,self.token)
        self.assertEqual(n.edges(*n.tail(self.base,self.token)),[])
        self.file.write_bytes(HEAD+DATA+b"1\t9\t999\tsecret.o\tf1\n")
        self.assertEqual(n.edges(*n.tail(self.base,self.token)),[(1,9,"object")])
        with self.assertRaises(ValueError):
            n.edges(self.file.read_bytes())

    def test_different_plan(self):
        n.mark(self.base,self.token)
        other=self.base/"elsewhere"
        other.mkdir()
        (other/"build.ninja").touch()
        with self.assertRaises(ValueError):
            n.tail(other,self.token)

    def test_compaction(self):
        self.file.write_bytes(HEAD+DATA)
        n.mark(self.base,self.token)
        for v in (b"",HEAD,HEAD+DATA.replace(b"sdk.a",b"xdk.a"),HEAD+DATA[:-1]):
            self.file.write_bytes(v)
            with self.assertRaises(ValueError):
                n.tail(self.base,self.token)

    def test_reject_bad_input(self):
        for x in (b"bad",HEAD.replace(b"v6",b"v8")+DATA,HEAD+DATA[:-1],HEAD+DATA+DATA,HEAD+b"2\t1\t0\ta\t1\n",
                  HEAD+b"2\t2\t0\ta.a\t1\n2\t2\t0\tb.o\t1\n",HEAD+b"\t3\t5\t0\ta.a\t1\n",
                  HEAD+b"2\t3\t0\tb.o\t1\n2\t2\t0\ta.o\t1\n",HEAD+b"0\t2\t0\tx.o\tnone\n"):
            with self.assertRaises(ValueError):
                n.edges(x)
        self.file.symlink_to(self.base/"build.ninja")
        with self.assertRaises(ValueError):
            n.mark(self.base,self.token)

    def test_zero_and_ties(self):
        items=n.edges(HEAD.replace(b"v6",b"v5")+b"0\t0\t0\ta.a\t7\n0\t1\t0\tb.o\t8\n")
        d=n.measure(items)
        self.assertEqual(d["peak"],1)
        self.assertEqual(d["kinds"]["archive"]["count"],1)
        self.assertEqual(d["kinds"]["archive"]["active_ms"],0)
        self.assertIn("No measurable",n.show(n.measure([]),"en"))

    def test_random_intervals(self):
        rng=Random(1602)
        for _ in range(140):
            rows=[]
            for i in range(rng.randrange(40)):
                start=rng.randrange(40)
                rows.append((start,start+rng.randrange(11),rng.choice(n.KINDS)))
            d=n.measure(rows)
            ticks=[[k for a,b,k in rows if a<=t<b] for t in range(d["window_ms"])]
            self.assertEqual(d["peak"],max(map(len,ticks),default=0))
            self.assertEqual(d["idle_ms"],ticks.count([]))
            self.assertEqual(d["mixed_ms"],sum(len(set(t))>1 for t in ticks))
            for k,stats in d["kinds"].items():
                self.assertEqual(stats["sum_ms"],sum(t.count(k) for t in ticks))
                self.assertEqual(stats["active_ms"],sum(k in t for t in ticks))
                self.assertEqual(stats["alone_ms"],sum({k}==set(t) for t in ticks))

    @unittest.skipUnless(which("ninja"),"need Ninja")
    def test_ninja(self):
        (self.base/"build.ninja").write_text(
            "rule gen\n  command = cp in $out\nbuild always: phony\nbuild sample.o: gen in always\nbuild lib.a: gen sample.o\n")
        data=self.base/"in"
        for i in range(2):
            t=self.base/f"state{i}"
            n.mark(self.base,t)
            data.write_bytes(b"more"*(i+1))
            subprocess.run(["ninja","-C",self.base],check=True,capture_output=True)
            rows=n.edges(*n.tail(self.base,t))
            self.assertEqual([r[2] for r in rows],["object","archive"])


if __name__=="__main__":
    unittest.main()
