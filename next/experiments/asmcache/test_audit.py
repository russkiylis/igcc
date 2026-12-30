# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic report mutations. Never save this fixture as benchmark output."""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase,main

import audit as a


def identity(name):
    return a.digest(name.encode())


def documents(relocate=0):
    ref=a.reference()
    profile=dict(compiler=ref["compiler"],archive=ref["archive"],plan=a.prefixes.PLAN_SHA,
                 options=ref["options"],scripts=a.scripts(),environment=a.digest(a.canonical(a.ENV)),
                 generated=a.digest(a.source()),
                 **{k:identity(k) for k in ("driver","plugin","assembler","flags")})
    headers=identity("headers")
    context=a.digest(a.canonical(dict(profile=profile,headers=headers)))
    timing=dict(compile_ns=4,prepare_ns=2,assemble_ns=1,ns=7)
    docs=[]
    parent=None
    cut=2000000+relocate
    shift=0
    samples=(ref["base"],ref["after"]["loop"],ref["rounds"][0])
    for slot,sample in zip("ABC",samples,strict=True):
        out=dict(obj=identity("o"+slot),deps=identity("deps"),stderr=a.digest(b""),status=0)
        asm=identity("asm"+slot)
        r=dict(source=sample["source"],headers=headers,context=context,parent=parent,
               seal=identity("seal"+slot),control=out,control_asm=asm,recorded_asm=asm,
               recording=dict(out),record=dict(timing),scan_ns=2,direct_ns=6,validation_ns=13,
               refresh_ns=15,replay_ns=0,replay=None,total_ns=30,bytes=135000000+relocate)
        if slot!="A":
            old=ref["after"]["loop" if slot=="B" else "value"]["mapped"]
            change=dict(old["changes"][0])
            for k in ("start","end","trial_start","trial_end"):
                change[k]+=relocate+shift
            delta=change["size_new"]-change["size_old"]
            trial=dict(**timing,through=old["through"],first_skipped=old["first_skipped"],
                       omitted=old["omitted"],old_cut=cut,new_cut=cut+delta,
                       changes=[change],checked_gap=cut-change["end"])
            r.update(replay=trial,replay_ns=12,total_ns=42,candidate=dict(out),joined_asm=asm)
            cut+=delta
            shift+=delta
        docs.append(dict(format=1,step=slot,profile=deepcopy(profile),rows={slot:r}))
        parent=r["seal"]
    return docs


def row(docs,k):
    return docs["ABC".index(k)]["rows"][k]


class Audit(TestCase):
    def setUp(self):
        self.docs=documents()

    def test_relocation(self):
        for offset in (0,98765):
            raw=a.canonical(documents(offset))
            rows=a.read(raw,a.digest(raw))
            self.assertEqual(list(rows),"A B C".split())
            self.assertEqual(rows["B"]["replay"]["new_cut"],rows["C"]["replay"]["old_cut"])

    def test_wire(self):
        raw=a.canonical(self.docs)
        for broken in (raw[:-2],raw+b"{}",raw.replace(b'"format":1',b'"format":2,"format":1',1),
                       b"\xff",b" ",b"[]"*600000):
            with self.assertRaises(ValueError):
                a.read(broken)
        with self.assertRaises(ValueError):
            a.read(raw+b" ",a.digest(raw))
        for doc in (self.docs[:2],self.docs[::-1],self.docs+[self.docs[0]],self.docs[0]):
            with self.assertRaises(ValueError):
                a.verify(doc)

    def test_input(self):
        for field in ("source","context","headers","seal","parent","unknown"):
            d=deepcopy(self.docs)
            row(d,"B")[field]=identity("tampered")
            with self.subTest(field=field),self.assertRaises(ValueError):
                a.verify(d)
        for field in ("archive","options","generated","plan","environment","scripts","compiler"):
            d=deepcopy(self.docs)
            for doc in d:
                doc["profile"][field]=identity("tampered")
                row(d,doc["step"])["context"]=a.digest(a.canonical(dict(
                    profile=doc["profile"],headers=identity("headers"))))
            with self.subTest(field=field),self.assertRaises(ValueError):
                a.verify(d)

    def test_controls(self):
        for key in ("control","candidate","recording"):
            for name in ("status","stderr","obj","deps"):
                d=deepcopy(self.docs)
                row(d,"C")[key][name]=False if name=="status" else identity("new")
                with self.subTest(key=key,name=name),self.assertRaises(ValueError):
                    a.verify(d)
        for key in ("control_asm","joined_asm","recorded_asm"):
            d=deepcopy(self.docs)
            row(d,"B")[key]=identity("new")
            with self.subTest(key=key),self.assertRaises(ValueError):
                a.verify(d)
        for attr in ("deps","obj"):
            d=deepcopy(self.docs)
            for k in ("control","recording","candidate"):
                row(d,"C")[k][attr]=row(d,"A")["control"]["obj"]
            with self.assertRaises(ValueError):
                a.verify(d)

    def test_boundaries(self):
        for slot in "BC":
            for key in a.CUT|a.CLOCK:
                d=deepcopy(self.docs)
                t=row(d,slot)["replay"]
                t[key]=[] if key=="changes" else t[key]+1
                with self.subTest(slot=slot,key=key),self.assertRaises(ValueError):
                    a.verify(d)
            for key in row(self.docs,slot)["replay"]["changes"][0]:
                d=deepcopy(self.docs)
                c=row(d,slot)["replay"]["changes"][0]
                c[key]=c[key]+1 if type(c[key]) is int else identity("altered")
                with self.subTest(slot=slot,key=key),self.assertRaises(ValueError):
                    a.verify(d)

    def test_consistent_individual_cut_but_wrong_parent_position(self):
        t=row(self.docs,"C")["replay"]
        for k in ("old_cut","new_cut","checked_gap"):
            t[k]+=100
        with self.assertRaisesRegex(ValueError,"two cuts"):
            a.verify(self.docs)

    def test_times_and_sizes(self):
        for key in (*a.INTERVALS,"total_ns","bytes","direct_ns"):
            for value in (-1,True,3.25,1<<80):
                d=deepcopy(self.docs)
                row(d,"A")[key]=value
                with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                    a.verify(d)

    def test_cli(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"chain.json"
            path.write_bytes(a.canonical(self.docs))
            pin=path.with_suffix(".sha256")
            saved=a.digest(path.read_bytes())
            pin.write_text(saved+"\n")
            cmd=[sys.executable,"-B",a.HERE/"audit.py",path,"--expect",a.saved_pin(pin)]
            ok=subprocess.run(cmd,capture_output=True,check=True)
            self.assertIn(b"Verified SHA-256",ok.stdout)
            path.write_bytes(path.read_bytes()+b" ")
            self.assertEqual(subprocess.run(cmd,capture_output=True).returncode,2)
            pin.write_text(saved+"  chain.json\n")
            with self.assertRaises(ValueError):
                a.saved_pin(pin)


if __name__=="__main__":
    main()
