# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the A-only runner with synthetic, deterministic GCC byte streams."""
from contextlib import ExitStack
from pathlib import Path
import shutil
from subprocess import CompletedProcess
from unittest import TestCase,main
from unittest.mock import patch

import anchored as a
import test_asmcache as t
import run_cache as r
import boundary as b


class Anchored(TestCase):
    def setUp(self):
        self.fake=t.Chain("test_chain")
        self.fake.setUp()
        self.addCleanup(self.fake.doCleanups)
        self.root=self.fake.root
        self.baseline=self.fake.stage("A")
        self.damaged=False
        self.called=[]
        self.final=b"\t.p2align 3\n\t.ident \"probe\"\n"
        self.trace=[]

    def unpack(self,work,archive):
        job=t.driver.Job(work,work/"ide"/r.INPUT,work,["-O0"],0)
        job.source.parent.mkdir(parents=True)
        job.source.write_bytes(t.A)
        self.fake.job=job

    def command(self,cmd,cwd):
        job=self.fake.job
        opts=dict(arg.split("=",1) for arg in cmd if str(arg).startswith("-fplugin-arg-"))
        if not opts:
            self.trace.append("scan" if "-M" in cmd else "S" if "-S" in cmd else
                              "c" if job.source in cmd else "assembler")
            return self.fake.command(cmd,cwd)
        self.trace.append("probe")
        self.assertEqual(set(opts),{"-fplugin-arg-delta-rollback","-fplugin-arg-delta-events",
                                    "-fplugin-arg-delta-through"})
        self.assertEqual(opts["-fplugin-arg-delta-through"],"3")
        state=Path(opts["-fplugin-arg-delta-rollback"])
        self.assertEqual(state,self.root/"A/state.bin")
        self.assertEqual(state.read_bytes(),t.entry(t.A)[0])
        self.assertEqual(job.source.read_bytes(),t.C)
        self.called.append(state)
        partial,events=t.transition(t.A,t.C,[1,2])
        tail=self.final.replace(b"probe",b"Probe") if self.damaged else self.final
        job.asm.write_bytes(partial[:partial.index(b.POISON)]+tail+b.POISON)
        job.dep.write_bytes(self.fake.command([r.TOOL,"-M"],cwd).stdout)
        Path(opts["-fplugin-arg-delta-events"]).write_bytes(events)
        return CompletedProcess(cmd,0,b"",b"")

    def exercise(self,prior=None):
        with ExitStack() as stack:
            for fn,callback in (("run",self.command),("unpack",self.unpack),
                                ("versions",lambda data:t.INPUTS),
                                ("build",lambda work:work/"delta.so"),
                                ("group",lambda *args:([self.fake.job],{})),
                                ("profile",lambda *args:self.fake.profile)):
                stack.enter_context(patch.object(r,fn,callback))
            stack.enter_context(patch("driver.run",self.command))
            return a.run(self.root/"synthetic",self.root,prior)

    def files(self):
        return {p:(p.stat().st_mtime_ns,p.read_bytes()) for p in self.root.rglob("*") if p.is_file()}

    def test_only_A(self):
        original=self.files()
        x=self.exercise()
        self.assertTrue(x["accepted"])
        self.assertFalse(x["compared_previous_C"])
        self.assertEqual(x["anchor_seal"],self.baseline["seal"])
        self.assertEqual(x["replay"]["discarded"]["actual_bytes"],len(self.final))
        self.assertEqual(self.trace,["scan","probe","assembler","c","S","scan"])
        self.assertEqual(self.files(),original)
        self.assertEqual(self.called,[self.root/"A/state.bin"])
        for name in ("work","B","C"):
            self.assertFalse((self.root/name).exists())

    def test_existing_B_C_untouched(self):
        self.fake.stage("B")
        # Stage C under the exact source path used for the independent replay.
        work=self.root/"work"
        work.mkdir()
        self.unpack(work,None)
        with patch("run_cache.run",self.fake.command),patch("driver.run",self.fake.command),patch("builtins.print"):
            row=r.phase(self.fake.job,work/"delta.so",t.INPUTS,self.fake.profile,"C",self.root)
        shutil.rmtree(work)
        previous=dict(format=1,step="C",profile=self.fake.profile,rows={"C":row})
        original=self.files()
        x=self.exercise(previous)
        self.assertTrue(x["compared_previous_C"] and x["accepted"])
        previous["rows"]["C"]["joined_asm"]=self.baseline["control_asm"]
        with self.assertRaisesRegex(ValueError,"previous C disagreement"):
            self.exercise(previous)
        self.assertEqual(original,self.files())

    def test_rejected_tail_despite_controls(self):
        self.damaged=True
        result=self.exercise()
        self.assertFalse(result["accepted"])
        self.assertEqual(result["control"]["asm"],result["joined_asm"])
        self.assertEqual(result["control"]["obj"],result["candidate"]["obj"])
        self.assertEqual(result["replay"]["discarded"]["first_difference"]["after_function"],4)

    def test_intervals_and_file_end(self):
        base=a.load(self.root,"A",self.baseline["context"],t.A,None)
        stats=dict(first_skipped=2,old_cut=base.index[1][0],new_cut=2)
        assembled=b"XX"+b"\t.p2align 3\n"*3+b.POISON+b'\t.ident "probe"\n'
        ok=a.tail(base,assembled,stats)
        self.assertTrue(ok["equal"])
        self.assertEqual(ok["pieces"],3)
        self.assertEqual(ok["actual"],ok["expected"])
        for bad in (assembled.replace(b"align",b"aligN",1),assembled[:-1],assembled+b"extra"):
            self.assertFalse(a.tail(base,bad,stats)["equal"])
        for bad in (assembled.replace(b.POISON,b""),assembled+b.POISON):
            with self.assertRaisesRegex(ValueError,"partial guard"):
                a.tail(base,bad,stats)

    def test_stale_A_and_busy_directory(self):
        self.fake.header.write_bytes(b"new")
        with self.assertRaisesRegex(ValueError,"stale snapshot"):
            self.exercise()
        self.assertFalse(self.called)
        (self.root/"work").mkdir()
        sentinel=self.root/"work/sentinel"
        sentinel.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            self.exercise()
        self.assertEqual(sentinel.read_bytes(),b"keep")


if __name__=="__main__":
    main()
