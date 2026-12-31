# SPDX-License-Identifier: GPL-3.0-or-later
import os
from pathlib import Path
from struct import pack
import subprocess
from tempfile import TemporaryDirectory
import unittest

import groups as g
from precompute import packed,signature


def setUpModule():
    global old,grouped
    tmp = TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    old,grouped = g.build(Path(tmp.name).resolve())


class Groups(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.h,self.a,self.b,self.c,self.missing,self.common = [
            root/name for name in ("chosen.h","a.cpp","b.cpp","c.cpp","missing.h","common.h")]
        for p in self.h,self.a,self.b,self.c,self.common:
            p.write_bytes(bytes(p.name,"ascii"))
        self.owners = dict(zip(map(bytes,(self.h,self.a,self.b,self.c,self.missing,self.common)),
                               (7,1,2,4,2,3),strict=True))
        self.roles = {bytes(self.common):3}
        self.plan = g.layout(self.h,self.owners,self.roles,3)

    def stamps(self):
        return [signature(old,packed(self.h,[p for p,mask in self.owners.items() if mask&(1<<i)]))
                for i in range(3)]

    def test_exact_original_and_commands(self):
        original = self.stamps()
        baseline = g.run(grouped,self.plan)
        for role,actual in zip(self.plan.roles,self.plan.parse(baseline),strict=True):
            paths = [p for p,m in self.owners.items() if (m,self.roles.get(p,0))==role]
            packet = packed(self.h,[*paths,bytes(self.h)])
            self.assertEqual(actual.hex(),signature(old,packet))
        def compare(count):
            slow = sum(1<<i for i,x in enumerate(self.stamps()) if x==original[i])
            live = g.run(grouped,self.plan)
            for candidates in range(8):
                result = self.plan.remaining(baseline,live,candidates,frozen=True)
                self.assertEqual(result,slow&candidates)
            self.assertEqual(slow.bit_count(),count)
        compare(3)
        self.h.write_bytes(b"approved separately")
        compare(3)
        self.a.write_bytes(b"new body")
        compare(2)
        self.missing.touch()
        compare(1)
        self.c.write_bytes(b"new body")
        compare(0)

    def test_timestamp_parity(self):
        baseline = g.run(grouped,self.plan)
        alt = g.layout(self.h,self.owners,{**self.roles,bytes(self.a):1},3)
        self.assertNotEqual(self.plan.request,alt.request)
        when = self.a.stat().st_mtime_ns+2_000_000_000
        os.utime(self.a,ns=(when,when))
        self.assertEqual(self.plan.remaining(baseline,g.run(grouped,self.plan),7,frozen=True),6)
        self.assertEqual(self.plan.remaining(baseline,g.run(grouped,alt),7,frozen=True),0)

    def test_alias_fanout(self):
        alias = self.b.with_name("alias")
        os.link(self.b,alias)
        other = self.b.with_name("link")
        other.symlink_to(alias)
        owners = dict(self.owners)
        owners[bytes(other)] = 4
        layout = g.layout(self.h,owners,{},3)
        ref = g.run(grouped,layout)
        other.unlink()
        other.symlink_to(self.b)
        self.assertEqual(layout.remaining(ref,g.run(grouped,layout),7,frozen=True),3)
        self.b.write_bytes(b"affected through two names")
        self.assertEqual(layout.remaining(ref,g.run(grouped,layout),7,frozen=True),1)

    def refused(self,raw):
        result = subprocess.run([grouped],input=raw,env=g.ENV,capture_output=True,timeout=5)
        self.assertEqual((result.returncode,result.stdout,result.stderr),(1,b"",b""))

    def test_outer_frame(self):
        raw = self.plan.request
        for n in (0,1,len(g.MAGIC)-1,len(g.MAGIC),len(g.MAGIC)+32,len(raw)//2,
                  len(raw)-33,len(raw)-32,len(raw)-31,len(raw)-1):
            self.refused(raw[:n])
            self.refused(raw[:n]+bytes([raw[n]^1])+raw[n+1:])
        self.refused(raw+b"x")
        prefix = g.MAGIC+b"\0"*32
        for body in (prefix+pack(">I",0),prefix+pack(">II",32769,0),
                     prefix+pack(">II",1,2**32-1),raw[:-32]+b"x"):
            self.refused(body+g.sha(body))

    def test_bad_inner_packet_even_with_recomputed_checksum(self):
        a,b,h = map(bytes,(self.a,self.b,self.h))
        one = packed(self.h,[a,h])
        two = packed(self.h,[b,h])
        for broken in (one,packed(self.b,[h,b]),packed(self.h,[h]),two[:-len(h)-1],
                       packed(self.h,[b,b,h]),two[:-1],two+b"\0",two.replace(b,b"relative"),
                       two.replace(b+b"\0"+h,h+b"\0"+b),two.replace(b"igcc-inputs-1",b"wrong")):
            self.refused(g.envelope([one,broken],b"\0"*32))

    def test_no_partial_response(self):
        for bad in (b".include data",b".incbin",b"pragma GCC dependency",b"\xef\xbb\xbfchosen.h"):
            self.c.write_bytes(bad)
            self.refused(self.plan.request)
        self.c.unlink()
        os.mkfifo(self.c)
        self.refused(self.plan.request)

    def test_bad_requests_and_replies(self):
        h,a = bytes(self.h),bytes(self.a)
        for owners,roles in (({h:7},{}),({h:6,a:1},{}),({h:7,a:8},{}),({h:7,a:True},{}),
                             ({h:7,a:1},{a:2}),({h:7,a:1},{b"/unknown":1})):
            with self.assertRaises(ValueError):
                g.layout(self.h,owners,roles,3)
        response = g.run(grouped,self.plan)
        self.assertFalse(self.plan.remaining(response,response,7))
        for bad in (None,b"",response[:-1],response+b"x",response[::-1],
                    response[:32]+b"x"+response[33:]):
            self.assertFalse(self.plan.remaining(response,bad,7,frozen=True))

    def test_boundaries(self):
        header = bytes(self.h)
        for target in (65535,65536,65537,131072):
            missing = bytes(self.h.parent/"absent")+b"/"
            names = {header:1}
            i = 0
            while target-len(g.layout(self.h,names,{},1).request if i else b"")>950:
                name = (missing+b"%08d/"%i).ljust(650,b"x")
                names[name] = 1
                i += 1
            left = target-len(g.layout(self.h,names,{},1).request)
            names[(missing+b"z").ljust(left-1,b"y")] = 1
            plan = g.layout(self.h,names,{},1)
            self.assertEqual(len(plan.request),target)
            result, = plan.parse(g.run(grouped,plan))
            self.assertEqual(result.hex(),signature(old,packed(self.h,names)))
            self.refused(plan.request[:-1])


if __name__=="__main__":
    unittest.main()
