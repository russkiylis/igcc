# SPDX-License-Identifier: GPL-3.0-or-later
"""Use real Linux x86-64 ELF objects. No linking or execution."""
from pathlib import Path
import os
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase,main,SkipTest

import probe as p
import elf

CPP=b"""
namespace Utils {
struct TriState { int n; static const TriState Default,Enabled,Disabled; };
}
Utils::TriState choose(int i) {
    using Utils::TriState;
    if(i==1) return TriState::Enabled;
    if(i==2) return TriState::Disabled;
    if(i==3) return TriState::Default;
    return TriState::Default;
}
"""


def select():
    gnu=os.environ.get("IGCC_ELF_TEST_GNU")=="1"
    if not gnu and shutil.which("clang++"):
        return ["clang++","--target=x86_64-linux-gnu"]
    compiler=str(p.TOOL) if gnu and p.TOOL.is_file() else "g++"
    if shutil.which(compiler) and subprocess.check_output([compiler,"-dumpmachine"]).strip()==b"x86_64-linux-gnu":
        return [compiler]
    if gnu:
        raise RuntimeError("IGCC_ELF_TEST_GNU requires native x86_64-linux-gnu G++")
    raise SkipTest("requires clang++ with the Linux x86-64 target or native x86_64-linux-gnu g++")


def source(cc,text):
    data=subprocess.run([*cc,"-x","c++","-O0","-fPIC","-S","-fno-verbose-asm","-o","-","-"],
                        input=text,capture_output=True,check=True).stdout
    # Clang omits one space in the directive. Match the GCC-only input grammar.
    return data.replace(b",@function",b", @function")


def assemble(cc,data):
    with TemporaryDirectory() as tmp:
        dst=Path(tmp)/"result.o"
        subprocess.run([*cc,"-x","assembler","-c","-o",dst,"-"],input=data,check=True)
        return dst.read_bytes(),1


def change(a,b):
    x,y=p.one_body(a),p.one_body(b)
    return dict(symbol=p.digest(x[0]),old=p.digest(x[2]),new=p.digest(y[2]),
                start=0,end=len(a),trial_start=0,trial_end=len(b))


class Probe(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cc=select()
        cls.before=source(cls.cc,CPP)
        cls.after=source(cls.cc,CPP.replace(b"\n    return TriState::Default;",b"\n    return TriState::Enabled;"))
        cls.old=elf.Object(assemble(cls.cc,cls.before)[0])
        cls.new=elf.Object(assemble(cls.cc,cls.after)[0])
        cls.edit=change(cls.before,cls.after)

    def mini(self,data):
        return assemble(self.cc,data)

    def test_real_object(self):
        proposal,stats=p.proposal(self.old,self.before,self.after,self.edit,self.mini)
        self.assertEqual(proposal,self.new.raw)
        self.assertEqual(stats["loads"],4)
        self.assertEqual(stats["changed_load"],3)
        self.assertEqual(stats["proposed_sha256"],p.digest(self.new.raw))
        delta=elf.compare(self.old,self.new)
        self.assertEqual(delta["changed_payloads"],{"rela":1})
        self.assertEqual(delta["relocation_fields"],{"changed_entries":1,"symbol":1,"different_name":1})

    def test_three_controls(self):
        with TemporaryDirectory() as tmp:
            work=Path(tmp).resolve()
            cache=work/"store"
            rows={}
            data=(source(self.cc,CPP.replace(b"i==1",b"i==11")),self.before,self.after)
            for k,src in zip("ABC",data,strict=True):
                (cache/k).mkdir(parents=True)
                (cache/k/"assembly.bin").write_bytes(src)
                rows[k]=dict(control_asm=p.digest(src),control=dict(obj=p.digest(self.mini(src)[0])),
                             source="test",seal="test",replay=dict(changes=[self.edit]))
            trace=[]
            def build(work,k,src):
                trace.append(k)
                if k=="C":
                    self.assertTrue((work/"candidate.bin").is_file())
                return self.mini(src)
            result=p.controls(cache,work,rows,build)
            self.assertEqual(trace,["A","B","sample","C"])
            self.assertEqual(result["trial"]["status"],"exact")
            self.assertEqual((work/"candidate.bin").read_bytes(),self.new.raw)
            rows["A"]["control"]["obj"]=p.digest(b"wrong")
            with self.assertRaisesRegex(ValueError,"control.obj mismatch"):
                p.controls(cache,work,rows,build)

    def test_other_edits(self):
        for bad in (self.before,self.before.replace(p.DEFAULT,p.ENABLED),
                    self.after.replace(b"@GOTPCREL",b"@PLT",1),
                    self.after.replace(b"retq",b"nop\n\tretq") if b"retq" in self.after else
                    self.after.replace(b"\tret",b"\tnop\n\tret")):
            with self.assertRaises(ValueError):
                p.instructions(self.before,bad,change(self.before,bad))

    def test_wrong_reference_or_instruction(self):
        name=p.one_body(self.before)[0]
        f=self.old.function(name)
        target=self.old.single(p.DEFAULT)
        old=[q for q in self.old.inside(f) if q.symbol==target][-1]
        for at in (old.position+16,old.position+8,
                   self.old.sections[f.section].offset+old.offset-1):
            raw=bytearray(self.old.raw)
            raw[at]^=1
            with self.assertRaises(ValueError):
                p.proposal(elf.Object(bytes(raw)),self.before,self.after,self.edit,self.mini)

    def test_malformed(self):
        raw=self.old.raw
        for broken in (raw[:4],raw[:-1],raw[:18]+b"\0\0"+raw[20:],
                       raw[:40]+b"\xff"*8+raw[48:]):
            with self.assertRaises(ValueError):
                elf.Object(broken)

    def test_real_extended_tables(self):
        # Force both extended section headers and SHT_SYMTAB_SHNDX.
        prefixes=b"".join(b'.section .prefix%d,"a",@progbits\n.byte 0\n'%i for i in range(0xff00))
        extra=(b'.section .text.final,"ax",@progbits\n\t.globl last\n\t.type last, @function\n'
               b'last:\n\tret\n\t.size last,.-last\n')
        obj=elf.Object(self.mini(prefixes+extra)[0])
        self.assertTrue(obj.extended)
        self.assertTrue(obj.inventory()["symbol_indices"])
        self.assertGreaterEqual(obj.function(b"last").section,0xff00)
        self.assertEqual(obj.name(obj.function(b"last").section),b".text.final")


if __name__=="__main__":
    main()
