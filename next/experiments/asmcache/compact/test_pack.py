# SPDX-License-Identifier: GPL-3.0-or-later
"""Round trips and damaged generations on deterministic substitute inputs."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase,main
from unittest.mock import patch
import zlib

import pack as p
import test_asmcache as t
from snapshot import canonical,digest

N=512
entry=t.entry
transition=t.transition


def expanded(src):
    """Same assembly in the suffix, but a changed stack flag and one late dump."""
    state,assembly,events=entry(src)
    state=bytearray(state)
    assembly=bytearray(assembly)
    for i in range(5,N+1):
        label=b"templated_function_%d"%i
        a=len(assembly)
        assembly.extend(b"\t.type\t"+label+b", @function\n"+label+b":\n"+
                        b"\tmov $13, %eax\n\tret\n\t.size\t"+label+b", .-"+label+b"\n")
        payload=(b"template %d returns int\n"%i)+b"expr = variable + constant\n"*24
        if i==N and src!=t.A:
            payload+=b"new data beyond the first skip\n"
        align=32 if i==N-1 and src==t.C else 16
        state.extend(p.FRAME.pack(len(payload),i,i+1,i,a,len(assembly),i,i+1,0,1,align,16))
        state.extend(payload)
    return bytes(state),bytes(assembly),events


def partial(old,new,ids):
    data,events=transition(old,new,ids)
    return data,events.replace(b"done 4 ",b"done %d "%N)


def fixture(case,large=False):
    tmp=TemporaryDirectory()
    case.addCleanup(tmp.cleanup)
    case.dest=Path(tmp.name).resolve()/"packed"
    fake=t.Chain("test_chain")
    fake.setUp()
    case.addCleanup(fake.doCleanups)
    case.src=fake.root
    def reports():
        return [dict(format=1,step=k,profile=fake.profile,rows={k:fake.stage(k)}) for k in "ABC"]
    if large:
        with patch.object(t,"entry",expanded),patch.object(t,"transition",partial),\
             patch.object(t,"RECORD",t.RECORD.replace(b"done 4 ",b"done %d "%N)):
            case.docs=reports()
    else:
        case.docs=reports()
    case.rows=p.report_rows(case.docs)


class Roundtrip(TestCase):
    def test_large(self):
        fixture(self,True)
        def frozen():
            return {q:(q.stat().st_mtime_ns,digest(q.read_bytes())) for q in self.src.rglob("*") if q.is_file()}
        before=frozen()
        report=p.run(self.dest,t.INPUTS,self.docs,self.src)
        self.assertEqual(frozen(),before)
        self.assertEqual(report["total"]["compared_files"],15)
        self.assertLess(report["total"]["compact_files"],report["total"]["original_bytes"])
        self.assertLess(report["total"]["compact_payload_z"],report["total"]["independent_payload_z"])
        self.assertEqual(report["rows"]["B"]["payload_exceptions"],2)
        self.assertEqual(report["rows"]["C"]["header_exceptions"],2)
        # A new interpreter has no path to the source snapshots.
        code=("import sys,json,pack,test_asmcache as t; "
              "print(json.dumps(pack.run(pack.Path(sys.argv[1]),t.INPUTS,json.load(sys.stdin))))")
        new=subprocess.run([sys.executable,"-B","-c",code,self.dest],cwd=Path(p.__file__).parent,
                           input=canonical(self.docs),capture_output=True,check=True)
        reopened=json.loads(new.stdout)
        for k in "ABC":
            self.assertEqual(reopened["rows"][k]["seal"],self.rows[k]["seal"])
        self.assertEqual(reopened["total"]["compared_files"],0)

    def test_interrupted_write(self):
        fixture(self)
        real=p.write_file
        def interrupt(path,data):
            if path.name=="events.z" and (self.dest/"A").exists():
                raise OSError("out of space")
            real(path,data)
        with patch.object(p,"write_file",interrupt),self.assertRaisesRegex(OSError,"space"):
            p.run(self.dest,t.INPUTS,self.docs,self.src)
        self.assertEqual({q.name for q in self.dest.iterdir()},{"A"})
        with self.assertRaises((OSError,ValueError)):
            p.reopen(self.dest,t.INPUTS,self.docs)

    def test_invalid_destination(self):
        fixture(self)
        with self.assertRaises(ValueError):
            p.pack(self.src,self.src/"A/forbidden",t.INPUTS,self.docs)
        self.assertFalse((self.src/"A/forbidden").exists())
        self.dest.mkdir()
        with self.assertRaises(ValueError):
            p.pack(self.src,self.dest,t.INPUTS,self.docs)


class Damage(TestCase):
    def setUp(self):
        fixture(self)
        self.report=p.run(self.dest,t.INPUTS,self.docs,self.src)

    def test_stale_parent(self):
        base=p.restore(self.dest,"A",None,self.rows["A"],t.INPUTS)
        wrong_stamp=replace(base,stamp=digest(b"new storage"))
        wrong_origin=replace(base,snap=replace(base.snap,seal=digest(b"different recording")))
        for previous in (None,wrong_stamp,wrong_origin):
            with self.assertRaises(ValueError):
                p.restore(self.dest,"B",previous,self.rows["B"],t.INPUTS)

    def test_all_files(self):
        for name in sorted(p.NAMES):
            path=self.dest/"B"/name
            original=path.read_bytes()
            for broken in (original[:-1],bytes([original[0]^1])+original[1:],None):
                if broken is None:
                    path.unlink()
                else:
                    path.write_bytes(broken)
                with self.subTest(name=name),self.assertRaises((ValueError,OSError)):
                    p.run(self.dest,t.INPUTS,self.docs)
                path.write_bytes(original)

    def test_wrong_transition(self):
        docs=deepcopy(self.docs)
        docs[1]["rows"]["B"]["replay"]["old_cut"]+=1
        with self.assertRaisesRegex(ValueError,"transition"):
            p.run(self.dest,t.INPUTS,docs)

    def test_changed_body_after_resealing(self):
        folder=self.dest/"C"
        path=folder/"assembly.z"
        raw=zlib.decompress(path.read_bytes())
        raw=bytes([raw[0]^1])+raw[1:]
        data=zlib.compress(raw)
        path.write_bytes(data)
        manifest=json.loads((folder/"manifest.json").read_bytes())
        manifest["entries"]["assembly.z"]=[p.signature(raw),p.signature(data)]
        content=canonical(manifest)
        (folder/"manifest.json").write_bytes(content)
        (folder/"complete").write_bytes(digest(content).encode()+b"\n")
        with self.assertRaisesRegex(ValueError,"reconstructed bytes"):
            p.run(self.dest,t.INPUTS,self.docs)

    def test_streams(self):
        foo=self.dest/"bad"
        raw=b"stream"
        for content in (zlib.compress(raw)+zlib.compress(raw),zlib.compress(raw)[:-1],
                        zlib.compress(b"x"*200000),b"bad stream"):
            foo.write_bytes(content)
            with self.assertRaises(ValueError):
                p.inflate(foo,[p.signature(raw),p.signature(content)],128)

    def test_broken_frames(self):
        old=p.restore(self.dest,"A",None,self.rows["A"],t.INPUTS).snap
        stats=self.rows["B"]["replay"]
        good=zlib.decompress((self.dest/"B/state.z").read_bytes())
        for patch in (b"",good[:-1],good+good,p.MAGIC+p.ENTRY.pack(1,7),
                      p.MAGIC+p.ENTRY.pack(5,1),p.MAGIC+p.ENTRY.pack(1,1)+b"short"):
            with self.assertRaises(ValueError):
                p.decode_state(old,patch,stats)


if __name__=="__main__":
    main()
