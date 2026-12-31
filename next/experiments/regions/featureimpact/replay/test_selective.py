# SPDX-License-Identifier: GPL-3.0-or-later
"""Differential tests with synthetic compiler records and genuine filesystem changes."""
from contextlib import chdir
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from selective import REGIONS,Native,digest,h,m
sys.path.insert(0,str(REGIONS/"featureninja"))
from ninja_graph import Plan

OLD = b"#define QT_FEATURE_one 1\n#define QT_FEATURE_two -1\n"
FIRST = h.flip(OLD,"QT_FEATURE_one")
SECOND = h.flip(OLD,"QT_FEATURE_two")


class Replay(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        here = chdir(temp.name)
        here.__enter__()
        self.addCleanup(here.__exit__,None,None,None)
        root = Path.cwd()
        self.sources = [root/f"unit{i}.cpp" for i in range(6)]
        self.header = root/"selected.h"
        self.header.write_bytes(OLD)
        self.common = root/"common.h"
        self.common.write_bytes(b"#define LIB 1\n")
        self.negative = Path("missing.h")
        self.alias = root/"alias.h"
        self.other = root/"another.h"
        self.real = root/"original.h"
        self.real.write_bytes(b"const char *path = __FILE__;\n")
        os.link(self.real,self.other)
        self.alias.symlink_to(self.real)
        self.dupe = root/"future.h"
        self.dupe.write_bytes(b"\xef\xbb\xbf"+SECOND)
        tool = SimpleNamespace(ref="control",trial="instrument",
                               env=dict(PATH="/usr/bin:/bin",LC_ALL="C",TMPDIR=str(root),
                                        SOURCE_DATE_EPOCH="1750000000"),
                               identities={k:digest(k.encode()) for k in
                                           ("base","trace","base_cc1plus","trace_cc1plus","assembler")})
        self.plan = plan = object.__new__(Plan)
        plan.tool,plan.flags,plan.header = tool,h.FIXED,self.header
        plan.outputs = {s:Path("CMakeFiles/demo.dir")/(s.name+".o") for s in self.sources}
        store = self.store = h.Store(Path("fixture"),create=True)
        stat = self.header.stat()
        target = f"{stat.st_dev} {stat.st_ino}"
        controls = {}
        for n,src in enumerate(self.sources):
            src.write_text(f"int sample{n};\n")
            visits = 2 if n==5 else 1
            events = f"f {target} {len(OLD)}\n"*visits
            Path("events").write_text("regions 1\n"+events+f"end {visits} 0\n")
            logs = [f"d {target} QT_FEATURE_{key}\n" for key in ("one","two")]
            if n==4:
                logs.append(f"u {target} QT_FEATURE_one\n")
            Path("features.log").write_text("features 1\n"+"".join(logs)+f"end {len(logs)}\n")
            seen = [src,self.header]
            if n in (1,2):
                seen.append(self.common)
            if n==3:
                seen.append(self.alias)
            if n==0:
                seen.append(self.dupe)
            searches = [b"h"+bytes(path) for path in seen]
            if n in (0,1):
                searches.append(b"h"+bytes(self.negative))
            Path("search").write_bytes(b"\0".join([b"lookups 1",*searches,b"end %d"%len(searches),b""]))
            dep = b"file.o: "+b" ".join(bytes(p.resolve()) for p in seen)+b"\n"
            obj = b"\x7fELF"+src.name.encode()
            controls[src.name] = [digest(obj),digest(plan.target(src,dep,restore=True))]
            self.assertEqual(store.publish(plan,src,(0,b"",obj,dep),True)[1]["rule"],"captured")
        self.seal = store.seal(plan,self.sources,controls)
        self.index = Native(store,plan,self.seal,frozen=True)

    def control(self):
        decisions = h.lookup(self.store,self.plan,self.sources,self.seal,frozen=True)
        return {src:pair for src,(_,pair) in decisions.items() if pair is not None}

    def hits(self):
        return self.index.hits(self.store,self.plan,self.sources,frozen=True)

    def compare(self):
        observed = self.hits()
        self.assertEqual(observed,self.control())
        return [i for i,s in enumerate(self.sources) if s in observed]

    def test_real_edits(self):
        # 4 header states x all combinations of two primaries, a shared
        # header and one newly available lookup. Always keep the same index.
        files = [*self.sources[:2],self.common]
        baseline = [(p,p.read_bytes(),p.stat().st_mtime_ns) for p in files]
        for edit in (OLD,FIRST,SECOND,OLD+b"// comment\n"):
            self.header.write_bytes(edit)
            for bits in range(16):
                with self.subTest(change=edit,mask=bits):
                    for i,(p,raw,mtime) in enumerate(baseline):
                        p.write_bytes(raw+(b"// changed\n" if bits&(1<<i) else b""))
                        os.utime(p,ns=(mtime,mtime))
                    if bits&8:
                        self.negative.touch()
                    else:
                        self.negative.unlink(missing_ok=True)
                    found = self.compare()
                    if bits==0:
                        expected = {OLD:list(range(6)),FIRST:[0,1,2,3],SECOND:[1,2,3,4]}
                        self.assertEqual(found,expected.get(edit,[]))

    def test_timestamp_alone(self):
        def touch(p):
            ns = p.stat().st_mtime_ns+2_000_000_000
            os.utime(p,ns=(ns,ns))
        touch(self.sources[0])
        self.assertEqual(self.compare(),list(range(6)))
        touch(self.common)
        self.assertEqual(self.compare(),[0,3,4,5])

    def test_stricter_route(self):
        self.header.write_bytes(FIRST)
        self.assertEqual(self.compare(),[0,1,2,3])
        self.alias.unlink()
        self.alias.symlink_to(self.other)
        self.assertTrue(self.alias.samefile(self.real))
        earlier = self.control()
        self.assertIn(self.sources[3],earlier)
        del earlier[self.sources[3]]
        self.assertEqual(self.hits(),earlier)

    def test_ambiguous_selected_identity(self):
        os.link(self.header,"second.h")
        self.assertEqual(self.compare(),[])

    def test_unavailable_negative_prefix(self):
        # This lookup used to fail. A dangling link still fails, but its
        # identity and failed prefix must be bound to the same observation.
        expected = self.control()
        self.negative.symlink_to("still-missing.h")
        self.assertEqual(self.control(),expected)
        for src in self.sources[:2]:
            del expected[src]
        self.assertEqual(self.hits(),expected)

    def test_invalid_context(self):
        self.assertFalse(self.index.hits(self.store,self.plan,self.sources))
        self.plan.flags += ("-g3",)
        self.assertEqual(self.compare(),[])
        self.plan.flags = h.FIXED
        self.plan.tool.identities["assembler"] = digest(b"updated")
        self.assertEqual(self.compare(),[])
        with self.assertRaises(ValueError):
            Native(self.store,self.plan,digest(b"different"),frozen=True)

    def test_corruption(self):
        pin = self.hits()[self.sources[1]][0]
        m.slots.shard(self.store.blobs,pin).write_bytes(b"wrong")
        self.assertEqual(self.compare(),[0,2,3,4,5])
        dep = self.hits()[self.sources[2]][1]
        m.slots.shard(self.store.blobs,digest(dep)).write_bytes(b"wrong")
        self.assertEqual(self.compare(),[0,3,4,5])
        Path("fixture/ready").write_bytes(b"wrong")
        self.assertEqual(self.compare(),[])


if __name__=="__main__":
    unittest.main()
