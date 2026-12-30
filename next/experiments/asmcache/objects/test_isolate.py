# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,main

import isolate as i
import test_probe as t


BODY=b"""
\t.text
\t.type\texample, @function
example:
 .cfi_startproc
 .cfi_personality 0x9b, DW.ref.__gxx_personality_v0
 .cfi_lsda 0x1b, .LLSDA
 .cfi_def_cfa_offset 16
 .fill 8,1,144
 call external
 ret
 .cfi_endproc
 .section .gcc_except_table,"a",@progbits
.LLSDA:
 .byte 255,255,1,0
 .text
\t.size\texample, .-example
"""
TAIL=b"""
 .type later, @function
later:
 call external
 ret
 .size later, .-later
 .section .rodata,"a",@progbits
 .quad later
"""


class Isolate(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cc=t.select()

    def build(self,work,tag,text):
        return t.assemble(self.cc,text)

    def sample(self,before=BODY,extra=b"",replace=None):
        with TemporaryDirectory() as tmp:
            base=Path(tmp)
            rows={}
            after=before.replace(b" .fill 8,1,144\n",b"")
            change=t.change(before,after)
            change["index"]=713
            for k,func in zip("AB",(before,after),strict=True):
                stream=func+TAIL+extra
                if k=="B" and replace:
                    stream=stream.replace(*replace)
                (base/k).mkdir()
                (base/k/"assembly.bin").write_bytes(stream)
                control=i.digest(t.assemble(self.cc,stream)[0])
                rows[k]=dict(control_asm=i.digest(stream),control=dict(obj=control),
                             replay=dict(changes=[change]))
            return i.run_pair(base,base,rows,self.build)

    def test_complete(self):
        report=self.sample()
        self.assertEqual(report["gaps"],[])
        self.assertEqual(report["text"]["section_delta"],-8)
        self.assertEqual(report["isolated_shifts"],{"-8":1})
        self.assertEqual(report["relocations"]["changed"]["offset"],2)
        self.assertTrue(report["checks"]["A"]["annotations"]["lsda"])

    def test_tail_change(self):
        report=self.sample(replace=(b"later:\n call",b"later:\n nop\n call"))
        self.assertIn("other text changed",report["gaps"])
        self.assertEqual(report["status"],"refused")

    def test_extra_local_call(self):
        report=self.sample(before=BODY.replace(b"call external",b"call later\n call external"))
        self.assertIn("unresolved function bytes or relocation identities",report["gaps"])

    def test_missing_lsda(self):
        bad=BODY.replace(b" .cfi_lsda 0x1b, .LLSDA\n",b"")
        with self.assertRaisesRegex(ValueError,"complete exception region"):
            self.sample(before=bad)


if __name__=="__main__":
    main()
