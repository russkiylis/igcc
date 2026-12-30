# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,main,skipUnless

import relayout as r
import test_probe as t
from test_isolate import BODY,TAIL

OLD=b" .fill 8,1,144\n"


class Relayout(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cc=t.select()

    def build(self,data):
        return t.assemble(self.cc,data)[0]

    def check(self,a,b,tail=TAIL,prefix=b""):
        obj=r.elf.Object(self.build(prefix+a+tail))
        candidate,report=r.proposal(obj,a,b,t.change(a,b),lambda k,d:t.assemble(self.cc,d),
                                    whole=prefix+a+tail)
        self.assertEqual(candidate,self.build(prefix+b+tail))
        return report

    def test_forward_reverse_and_identity(self):
        after=BODY.replace(OLD,b"")
        for a,b,move in ((BODY,after,-8),(after,BODY,8),(BODY,BODY,0)):
            with self.subTest(delta=move):
                report=self.check(a,b)
                self.assertEqual(report["body_delta"],move)
                self.assertEqual(report["relocations"]["entries"],3 if move else 0)

    def test_local_call(self):
        src=BODY.replace(b"call external",b"call later\n call external")
        trial=self.check(src,src.replace(OLD,b""))
        self.assertEqual(trial["local_calls"],1)

    def test_fde_lsda(self):
        changed=BODY.replace(OLD,b"").replace(b"255,255,1,0",b"255,255,2,0")
        trial=self.check(BODY,changed)
        self.assertEqual(trial["metadata"]["lsda_bytes"],4)

    def test_literal_offsets(self):
        src=BODY.replace(b"call external",b"leaq .LC22(%rip), %rdi\n call external")
        prefix=b'.section .rodata\n.LC8:\n\t.string\t"unused"\n.LC22:\n\t.string\t"options"\n'
        outside=self.check(src,src.replace(OLD,b""),prefix=prefix)
        self.assertGreater(outside["literal_input_bytes"],0)
        whole=prefix+src
        included=self.check(whole,whole.replace(OLD,b""))
        self.assertEqual(included["literal_input_bytes"],0)

    def test_missing_literals(self):
        src=BODY.replace(b"call external",b"leaq .LC22(%rip), %rdi\n call external")
        for text in (b"",b'\n.LC22:\n\t.long 1\n',b'\n.LC22:\n\t.string "A"\n'*2):
            with self.assertRaises(ValueError):
                r.string_declarations(src,src,text)
        with self.assertRaises(ValueError):
            r.string_declarations(src,src.replace(b".LC22",b".LC13"),b"")

    def test_refusals(self):
        for bad in (BODY.replace(b"call external",b"call changed"),
                    BODY.replace(b"255,255,1,0",b"255,255,1,0,0")):
            with self.assertRaises(ValueError):
                self.check(BODY,bad)

    def test_section_spacing(self):
        for n in (1,3,5,7):
            with self.subTest(n=n):
                changed=BODY.replace(OLD,b" .fill %d,1,144\n"%n)
                report=self.check(BODY,changed)
                self.assertEqual(report["text_delta"],n-8)
        with self.assertRaises(ValueError):
            r.aligned(9,3)

    def test_padding_from_next_definition(self):
        tail=TAIL.replace(b" .type later",b"\t.align 2\n\t.type\tlater")
        changed=BODY.replace(OLD,b" .fill 5,1,144\n")
        report=self.check(BODY,changed,tail)
        self.assertEqual(report["body_delta"],-3)
        self.assertEqual(report["text_delta"],-2)
        self.assertEqual(report["padding"],[0,1])

    def controls(self,tail,local=False):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            rows={}
            after=BODY.replace(OLD,b"")
            change=t.change(BODY,after)
            for k,src in (("A",BODY),("B",after)):
                text=src+tail
                (root/k).mkdir()
                (root/k/"assembly.bin").write_bytes(text)
                rows[k]=dict(control_asm=r.digest(text),control=dict(obj=r.digest(self.build(text))),
                             replay=dict(changes=[change]))
            tags=[]
            def build(work,tag,data):
                if tag=="B":
                    self.assertTrue((root/"candidate.bin").is_file())
                tags.append(tag)
                raw,ns=t.assemble(self.cc,data)
                if tag=="A":
                    (root/tag/"sample.o").write_bytes(raw)
                return raw,ns
            result=r.run_pair(root,root,rows,build,local)
            if result["status"]!="refused":
                self.assertEqual(tags,["A","old","new","B"])
            return result

    def test_freeze(self):
        self.assertEqual(self.controls(TAIL)["status"],"exact")

    def test_resolved_crossing_call(self):
        # A later direct call back into the edited function changes without
        # any relocation in the original ELF. Only full comparison catches it.
        tail=TAIL.replace(b"later:\n",b"later:\n call example\n")
        trial=self.controls(tail)
        self.assertEqual(trial["status"],"mismatch")
        self.assertEqual(trial["comparison"]["changed_payloads"],{"code":1})

    @skipUnless(r.DISASM.exists(),"no objdump")
    def test_crossing_with_disassembly(self):
        local=TAIL.replace(b"later:\n",b"later:\n call example\n leaq example(%rip), %rax\n jmp example\n")
        trial=self.controls(local,True)
        self.assertEqual(trial["status"],"exact",trial)
        self.assertEqual(trial["crossed"],{"call":1,"jmp":1,"lea":1})

    @skipUnless(r.DISASM.exists(),"no objdump")
    def test_interior_refused(self):
        trial=self.controls(TAIL.replace(b"later:\n",b"later:\n call example+1\n"),True)
        self.assertEqual(trial["status"],"refused",trial)
        self.assertIn("interior",trial["reason"])


if __name__=="__main__":
    main()
