# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,main

import audit_objects as a
import test_probe as fixture

p=a.p


class ObjectAudit(TestCase):
    @classmethod
    def setUpClass(cls):
        # The source of these counts is a real trio of ELF files made locally.
        compiler=fixture.select()
        left=fixture.source(compiler,fixture.CPP.replace(b"i==1",b"i==11"))
        middle=fixture.source(compiler,fixture.CPP)
        right=fixture.source(compiler,fixture.CPP.replace(b"\n    return TriState::Default;",
                                                        b"\n    return TriState::Enabled;"))
        cls.rows={}
        cls.profile=dict(driver="test driver",assembler="test assembler")
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            for k,src in zip("ABC",(left,middle,right),strict=True):
                (root/k).mkdir()
                (root/k/"assembly.bin").write_bytes(src)
                cls.rows[k]=dict(source=k,seal="seal"+k,control_asm=p.digest(src),
                    control=dict(obj=p.digest(fixture.assemble(compiler,src)[0])),
                    replay=dict(changes=[fixture.change(middle,right)]))
            result=p.controls(root,root,cls.rows,lambda work,k,src:fixture.assemble(compiler,src))
        cls.doc=dict(format=1,scripts=a.SCRIPTS,**cls.profile,**result)

    def verify(self,doc):
        return a.verify(doc,self.rows,self.profile)

    def test_local_controls(self):
        self.assertEqual(self.verify(self.doc)["trial"]["status"],"exact")

    def test_detached(self):
        for path in ("driver","scripts.elf.py","assembler","controls.A.asm","controls.C.obj",
                     "controls.B.source","controls.C.seal","trial.function","trial.proposed_sha256",
                     "trial.status"):
            mutated=deepcopy(self.doc)
            if path=="scripts.elf.py":
                mutated["scripts"]["elf.py"]="changed"
            else:
                target=mutated
                *parts,key=path.split(".")
                for part in parts:
                    target=target[part]
                target[key]="changed"
            with self.subTest(path=path),self.assertRaises(ValueError):
                self.verify(mutated)

    def test_trial(self):
        t=self.doc["trial"]
        for k,v in (("field_offset",t["field_offset"]+1),("reference_offset",-1),
                    ("from_symbol",t["to_symbol"]),("kind",0),("addend",-4.0),
                    ("changed_load",t["loads"]),("loads",True),("indexed_ns",t["indexed_ns"]+1),
                    ("ns",t["prepare_ns"]),("fragment_bytes",1<<62)):
            doc=deepcopy(self.doc)
            doc["trial"][k]=v
            with self.subTest(k=k),self.assertRaises(ValueError):
                self.verify(doc)

    def test_deltas(self):
        for pair,key,value in (("AB","length_delta",1),("BC","resized_sections",1),
                               ("AC","moved_sections",1),("BC","changed_payloads",{"code":1}),
                               ("AB","changed_payloads",{"code":20000000}),
                               ("BC","relocation_fields",{"changed_entries":1,"offset":1}),
                               ("AC","relocation_fields",{"unknown":1})):
            doc=deepcopy(self.doc)
            doc["changes"][pair][key]=value
            with self.subTest(pair=pair,key=key),self.assertRaises(ValueError):
                self.verify(doc)

    def test_json(self):
        with TemporaryDirectory() as tmp:
            f=Path(tmp)/"probe.json"
            data=p.s.canonical(self.doc)
            f.write_bytes(data)
            self.assertEqual(a.read(f,p.digest(data)),self.doc)
            with self.assertRaises(ValueError):
                a.read(f,p.digest(data+b" "))
            for damaged in (data[:-2],b'{"format":1,"format":1}'):
                f.write_bytes(damaged)
                with self.assertRaises(ValueError):
                    a.read(f,None)


if __name__=="__main__":
    main()
