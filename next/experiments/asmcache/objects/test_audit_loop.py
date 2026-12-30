# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from unittest import TestCase,main

import audit_loop as audit
import test_isolate as ti
import test_probe as t
import test_relayout as tr


class LoopAudit(TestCase):
    @classmethod
    def setUpClass(cls):
        cc=t.select()
        left=ti.BODY
        right=left.replace(tr.OLD,b"")
        change=t.change(left,right)
        cls.edit=dict(change,size_old=len(t.p.one_body(left)[2]),size_new=len(t.p.one_body(right)[2]))
        controls={}
        objects=[]
        for k,src in zip("AB",(left,right),strict=True):
            raw=t.assemble(cc,src+ti.TAIL)[0]
            obj=ti.i.elf.Object(raw)
            controls[k]=dict(**obj.inventory(),seal=k,obj=ti.i.digest(raw))
            objects.append(obj)
        cls.probe=dict(controls=controls,driver="g++",assembler="as",
                       changes={"AB":ti.i.elf.compare(*objects)})
        isolated=ti.Isolate("test_complete")
        isolated.cc=cc
        relayout=tr.Relayout("test_freeze")
        relayout.cc=cc
        first=isolated.sample()
        plain=relayout.controls(ti.TAIL)
        cls.miss=relayout.controls(ti.TAIL.replace(b"later:\n",b"later:\n call example\n"))
        common=dict(format=1,seals=dict(A="A",B="B"))
        failure=dict(status="refused",ns=123,reason="unsupported local reference")
        cls.docs=[dict(**common,scripts=audit.ISOLATION,driver="g++",assembler="as",report=first),
                  dict(**common,scripts=audit.RELAYOUT,objdump=None,report=plain),
                  dict(**common,scripts=audit.RELAYOUT,objdump="e"*64,report=failure)]

    def verify(self,docs):
        return audit.verify(docs,self.probe,self.edit)

    def test_exact_and_refused(self):
        reports=self.verify(self.docs)
        self.assertEqual([r["status"] for r in reports],["checks passed","exact","refused"])

    def test_mismatch_rejected_as_success(self):
        self.assertEqual(self.miss["status"],"mismatch")
        docs=deepcopy(self.docs)
        docs[1]["report"]=deepcopy(self.miss)
        control=dict(self.probe["controls"]["B"],bytes=self.miss["bytes"])
        alt=deepcopy(self.probe)
        alt["controls"]["B"]=control
        # A separate two-function case fits the shape but has stale call bytes.
        audit.attempt(docs[1]["report"],alt,docs[0]["report"],False)
        docs[1]["report"]["status"]="exact"
        with self.assertRaises(ValueError):
            self.verify(docs)

    def test_swapped_or_detached(self):
        with self.assertRaises(ValueError):
            self.verify([self.docs[0],self.docs[2],self.docs[1]])
        for i in range(3):
            docs=deepcopy(self.docs)
            docs[i]["seals"]=dict(A="B",B="A")
            with self.assertRaises(ValueError):
                self.verify(docs)

    def test_invented_success(self):
        for i,path,wrong in ((0,"status","refused"),(0,"full.A.digest","abc"),
                    (0,"text.section_delta",-7),(0,"checks.B.annotations.fde",False),
                    (0,"relocations.changed.offset",7),(0,"line_changes",[]),
                    (1,"obj","1"*64),(1,"moved_sections",0),(1,"old_assemble_ns",True),
                    (1,"relocations.entries",0),(1,"body_delta",-7),(1,"padding",[1,2]),
                    (2,"ns",0),(2,"reason",""),(2,"status","exact")):
            docs=deepcopy(self.docs)
            row=docs[i]["report"]
            *parts,key=path.split(".")
            for part in parts:
                row=row[part]
            row[key]=wrong
            with self.subTest(field=path),self.assertRaises((ValueError,KeyError)):
                self.verify(docs)

    def test_gap_ranges(self):
        changed=ti.i.differences(b"xy"*20,b"zy"*20)
        audit.differences(changed,40)
        changed["first"][4]=[1,7]
        with self.assertRaises(ValueError):
            audit.differences(changed,40)


if __name__=="__main__":
    main()
