# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest import TestCase,main
from unittest.mock import patch
import os
import subprocess
import sys

import boundary as b
import snapshot as s
import run_cache as r
import verify_cache as v
import driver

A=b"a\nb\nc\n"
B=b"x\nb\nc\n"
C=b"x\ny\nc\n"
INPUTS={"A":A,"B":B,"C":C}
SIG=b.digest(b"fixed build")
RECORD=b"span 1 1 1\nspan 2 2 2\nspan 3 1 2\ndone 4 0\n"


def entry(src):
    # A changed first function, a second possible change and an extra generated
    # function before the real cut. Inter-block directives are observable too.
    asm=b'\t.file "input.cpp"\n'
    frames=b""
    for i,op in enumerate((b"123" if src!=A else b"1",b"4567" if src==C else b"4",b"8",b"9"),1):
        start=len(asm)
        sym=b"f%d"%i
        asm+=(b"\t.text\n\t.type\t"+sym+b", @function\n"+sym+b":\n\tmov $"+op+
              b", %eax\n\t.size\t"+sym+b", .-"+sym+b"\n")
        frames+=b.FRAME.pack(len(op),i,i+1,i,start,len(asm),i,i+1,0,1,8,16)+op
        asm+=b"\t.p2align 3\n"
    return frames,asm+b"\t.ident \"probe\"\n",RECORD


def cuts(src):
    data,asm,_=entry(src)
    return b.frames(data,len(asm))


def transition(a,b1,changes):
    before,after=cuts(a),cuts(b1)
    cut=after[3][0]
    rows=[" ".join(map(str,(i,*before[i-1],*after[i-1]))) for i in changes]
    rows+=[f"checkpoint 4 {before[3][0]} {cut}",f"done 4 {len(changes)}"]
    return entry(b1)[1][:cut]+b.POISON+b"footer\n",("\n".join(rows)+"\n").encode()


def product(src):
    return b.Product(0,b"",b"object"+src,b"deps",1,{})


class Boundaries(TestCase):
    def test_real_cut(self):
        self.assertIn(b.CUT.encode(),b.source())
        self.assertNotIn(b.BOUNDARY.encode(),b.source())
        for old,new,changes in ((A,B,[1]),(B,C,[2]),(A,C,[1,2])):
            partial,events=transition(old,new,changes)
            asm,details=b.join(entry(old)[1],partial,cuts(old),events,3)
            self.assertEqual(asm,entry(new)[1])
            self.assertEqual(details["first_skipped"],4)
            self.assertGreater(details["checked_gap"],0)

    def test_gap_after_last_edit(self):
        p,e=transition(A,B,[1])
        # Old join stopped after f1. Both of these are past that point.
        start=cuts(B)[0][1]
        for tail in (p[start:].replace(b"$8",b"$7"),p[start:].replace(b".p2align",b".balign ",1)):
            with self.assertRaisesRegex(ValueError,"after final replacement"):
                b.join(entry(A)[1],p[:start]+tail,cuts(A),e,3)

    def test_refusals(self):
        p,e=transition(A,B,[1])
        for events in (e[:-1],e.splitlines(True)[0],e.replace(b"done 4",b"done 5"),
                       e.replace(b"checkpoint 4",b"checkpoint 3"),e.replace(b"checkpoint 4 ",b"checkpoint 4 8"),
                       b"continued 4 rolled back\n",e.replace(b"1 ",b"2 ",1),e+e):
            with self.subTest(events=events),self.assertRaises(ValueError):
                b.join(entry(A)[1],p,cuts(A),events,3)
        for trial in (p.replace(b"f1",b"xx"),p.replace(b"input",b"other"),
                      p+b.POISON,p.replace(b.POISON,b""),p[:50]):
            with self.assertRaises(ValueError):
                b.join(entry(A)[1],trial,cuts(A),e,3)

    def test_frames(self):
        state,asm,_=entry(A)
        for invalid in (b"",state[:-1],state+state,state[:7],b"\0"*len(state)):
            with self.assertRaises(ValueError):
                b.frames(invalid,len(asm))
        with self.assertRaises(ValueError):
            b.recorded(RECORD[:-1],cuts(A),3)


class Snapshots(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.snapshot=s.save(self.root,"A",SIG,A,None,entry(A),product(A),entry(A)[1],product(A))

    def load(self):
        return s.load(self.root,"A",SIG,A,None)

    def test_reopen(self):
        self.assertEqual(self.load().seal,self.snapshot)
        # A second interpreter knows only the disk location and expected inputs.
        code=("import sys; from pathlib import Path; from snapshot import load; "
              "print(load(Path(sys.argv[1]),'A',sys.argv[2],b'a\\nb\\nc\\n',None).seal)")
        p=subprocess.run([sys.executable,"-B","-c",code,self.root,SIG],cwd=b.HERE,
                         check=True,capture_output=True,text=True)
        self.assertEqual(p.stdout.strip(),self.snapshot)
        with self.assertRaises(ValueError):
            s.save(self.root,"A",SIG,A,None,entry(A),product(A),entry(A)[1],product(A))

    def test_stale_and_incomplete(self):
        for field,src in ((SIG,B),("0"*64,A)):
            with self.assertRaises(ValueError):
                s.load(self.root,"A",field,src,None)
        for key in (*s.PARTS,"complete","manifest.json"):
            path=self.root/"A"/key
            raw=path.read_bytes()
            for invalid in (raw[:-1],b"!"+raw[1:]):
                path.write_bytes(invalid)
                with self.assertRaises(ValueError):
                    self.load()
            path.unlink()
            with self.assertRaises(ValueError):
                self.load()
            path.write_bytes(raw)
        self.assertEqual(self.load().seal,self.snapshot)

    def test_linked_entry(self):
        path=self.root/"A/state.bin"
        alias=self.root/"alias"
        os.link(path,alias)
        with self.assertRaises(ValueError):
            self.load()
        path.unlink()
        path.symlink_to(alias)
        with self.assertRaises(OSError):
            self.load()

    def test_no_promotion(self):
        base=(self.root,"B",SIG,B,self.snapshot,entry(B),product(B),entry(B)[1],product(B))
        for candidate in (None,(product(A),entry(B)[1]),(product(B),entry(A)[1])):
            with self.assertRaises(ValueError):
                s.save(*base,candidate)
            self.assertFalse((self.root/"B").exists())
        with patch("snapshot.os.fsync",side_effect=OSError("disk full")),self.assertRaises(OSError):
            s.save(*base,(product(B),entry(B)[1]))
        self.assertEqual(list(self.root.iterdir()),[self.root/"A"])
        s.save(*base,(product(B),entry(B)[1]))
        with self.assertRaises(ValueError):
            s.load(self.root,"B",SIG,B,"0"*64)

    def test_diagnostics_and_dependencies(self):
        for k,w in (("status",1),("diagnostics",b"new warning"),("deps",b"changed"),("obj",b"bad")):
            other=product(A)
            setattr(other,k,w)
            with self.subTest(k=k),self.assertRaises(ValueError):
                s.checked(product(A),entry(A)[1],other,entry(A)[1])


class Chain(TestCase):
    """Simulated compiler streams exercise the runner, never count as GCC evidence."""
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.header=self.root/"included.h"
        self.wrong_frame=False
        self.header.write_bytes(b"initial")
        self.profile={**dict.fromkeys(("driver","assembler","plugin","flags","environment"),SIG),
                      "compiler":{"cc1plus":SIG,"target":"x86_64-linux-gnu"},
                      "archive":b.prefixes.ARCHIVE_SHA,"plan":b.prefixes.PLAN_SHA,
                      "generated":b.digest(b.source()),"scripts":r.scripts()}

    def command(self,cmd,cwd):
        job=self.job
        src=job.source.read_bytes()
        asm=entry(src)[1]
        dep=job.target.encode()+b": "+bytes(job.source)+b" "+bytes(self.header)+b"\n"
        if "-M" in cmd:
            return CompletedProcess(cmd,0,dep,b"")
        if "-S" in cmd:
            job.dep.write_bytes(dep)
            opts=dict(a.split("=",1) for a in cmd if str(a).startswith("-fplugin-arg-"))
            if opts:
                e=Path(opts["-fplugin-arg-delta-events"])
                if "-fplugin-arg-delta-record" in opts:
                    e.write_bytes(RECORD)
                    state=entry(src)[0]
                    if self.wrong_frame:
                        # Valid bounds, wrong location despite matching assembly.
                        frame=list(b.FRAME.unpack_from(state))
                        frame[5]-=1
                        state=b.FRAME.pack(*frame)+state[b.FRAME.size:]
                    Path(opts["-fplugin-arg-delta-record"]).write_bytes(state)
                else:
                    previous=A if src==B else B
                    self.assertEqual(Path(opts["-fplugin-arg-delta-rollback"]).read_bytes(),entry(previous)[0])
                    asm,events=transition(previous,src,[1] if src==B else [2])
                    e.write_bytes(events)
            job.asm.write_bytes(asm)
        else:
            if job.source in cmd:
                job.dep.write_bytes(dep)
            else:
                self.assertEqual(job.asm.read_bytes(),asm)
            job.obj.write_bytes(b"object"+src)
        return CompletedProcess(cmd,0,b"",b"")

    def stage(self,slot):
        work=self.root/("work-"+slot)
        work.mkdir()
        self.job=driver.Job(self.root,self.root/"source.cpp",work,["-O0"],0)
        with patch("run_cache.run",self.command),patch("driver.run",self.command),patch("builtins.print"):
            return r.phase(self.job,work/"delta.so",INPUTS,self.profile,slot,self.root)

    def test_chain(self):
        docs=[dict(format=1,profile=self.profile,step=k,rows={k:self.stage(k)}) for k in "ABC"]
        rows=v.verify(self.root,INPUTS,docs)
        self.assertEqual(rows["C"]["parent"],rows["B"]["seal"])
        for k in ("omitted","old_cut","new_cut","checked_gap"):
            changed=deepcopy(docs)
            changed[2]["rows"]["C"]["replay"][k]+=1
            with self.assertRaises(ValueError):
                v.verify(self.root,INPUTS,changed)
        with self.assertRaises(ValueError):
            v.verify(self.root,INPUTS,docs[:-1])

    def test_stale_header(self):
        self.stage("A")
        self.header.write_bytes(b"new value")
        with self.assertRaisesRegex(ValueError,"stale snapshot"):
            self.stage("B")
        self.assertFalse((self.root/"B").exists())

    def test_wrong_offsets(self):
        self.stage("A")
        self.wrong_frame=True
        with self.assertRaisesRegex(ValueError,"fresh changed frame mismatch"):
            self.stage("B")
        self.assertFalse((self.root/"B").exists())


if __name__=="__main__":
    main()
