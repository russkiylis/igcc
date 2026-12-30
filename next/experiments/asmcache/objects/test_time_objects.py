# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,main

import time_objects as t
import test_probe as fixture
import audit_pairs as audit


class Pairs(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cc=fixture.select()
        cls.b=fixture.source(cls.cc,fixture.CPP)
        cls.c=fixture.source(cls.cc,fixture.CPP.replace(b"\n    return TriState::Default;",
                                                       b"\n    return TriState::Enabled;"))

    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.cache=self.root/"cache"
        self.rows={}
        self.trace=[]
        for k,src in (("B",self.b),("C",self.c)):
            slot=self.cache/k
            slot.mkdir(parents=True)
            (slot/"assembly.bin").write_bytes(src)
            self.rows[k]=dict(control_asm=t.digest(src),
                control=dict(obj=t.digest(fixture.assemble(self.cc,src)[0])),
                replay=dict(changes=[fixture.change(self.b,self.c)]))
        self.files,self.change,_=t.stage(self.root,self.cache,self.rows,self.assemble)

    def assemble(self,root,name,data):
        self.trace.append(name)
        return fixture.assemble(self.cc,data)

    def baseline(self,src,out):
        self.trace.append("full")
        out.write_bytes(fixture.assemble(self.cc,src.read_bytes())[0])

    def run_pairs(self):
        return t.rounds(self.root,self.files,self.change,self.rows["C"]["control"]["obj"],
                        self.assemble,self.baseline)

    def test_order_and_digests(self):
        result=self.run_pairs()
        self.assertEqual(self.trace,["B"]+["full","sample","sample","full"]*2)
        for pair in result:
            self.assertEqual(pair["full"]["obj"],pair["replace"]["obj"])
            for k in pair["order"]:
                x=pair[k]
                self.assertEqual(x["ns"],x["produce_ns"]+x["read_check_ns"])
            x=pair["replace"]
            self.assertLessEqual(sum(x[k] for k in ("load_ns","index_ns","proposal_ns",
                                 "write_release_ns")),x["produce_ns"])

    def test_wrong_input(self):
        (self.root/"B.o").write_bytes(b"z"*self.files["B.o"][0])
        with self.assertRaisesRegex(ValueError,"digest changed"):
            self.run_pairs()

    def test_wrong_control(self):
        self.rows["C"]["control"]["obj"]=t.digest(b"wrong")
        with self.assertRaisesRegex(ValueError,"control mismatch"):
            self.run_pairs()

    def test_audit(self):
        pairs=self.run_pairs()
        trial=deepcopy(pairs[0]["replace"]["trial"])
        control=pairs[0]["full"]
        audit.verify_pairs(pairs,control,trial)
        self.assertEqual(len(audit.summary(pairs,"ns")["ratio"]),4)
        for path in ("order","replace.trial.to_symbol","full.obj","replace.read_check_ns",
                     "replace.trial.fragment_assemble_ns","replace.load_ns","replace.ns"):
            modified=deepcopy(pairs)
            target=modified[-1]
            *parts,key=path.split(".")
            for name in parts:
                target=target[name]
            target[key]=0
            with self.subTest(path=path),self.assertRaises(ValueError):
                audit.verify_pairs(modified,control,trial)


if __name__=="__main__":
    main()
