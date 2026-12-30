# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from dataclasses import replace
from unittest import TestCase,main

import audit
import boundary as b
import refresh as r
import test_asmcache as t
from snapshot import Snapshot


def sample(src):
    state,assembly,events=t.entry(src)
    index=t.cuts(src)
    return Snapshot(state,assembly,events,index,b.recorded(events,index,3),b.digest(src))


def stats(a=t.A,c=t.B,changes=(1,)):
    partial,events=t.transition(a,c,changes)
    return b.join(t.entry(a)[1],partial,t.cuts(a),events,3)[1]


def alter(snap,i,key):
    output=bytearray()
    for h,p in r.records(snap.state):
        if h[3]==i:
            if key=="payload":
                p=b"!"*len(p)
            else:
                h=list(h)
                idx=r.NAMES.index(key)
                h[idx]=1-h[idx] if "nothrow" in key else h[idx]+1
                if key=="next_uid":
                    h[idx]+=1
        output.extend(b.FRAME.pack(*h))
        output.extend(p)
    return replace(snap,state=bytes(output))


class Refresh(TestCase):
    def setUp(self):
        self.a=sample(t.A)
        self.b=sample(t.B)
        self.report=stats()

    def test_byte_accounting(self):
        for before,after,edits in ((t.A,t.B,(1,)),(t.B,t.C,(2,)),(t.A,t.C,(1,2))):
            old,new=sample(before),sample(after)
            changes=stats(before,after,edits)
            frags=r.extract(new,changes)
            self.assertEqual(set(frags),set(edits))
            asm,state,events,count=r.project(old,changes,frags)
            self.assertEqual((asm,state,events),(new.assembly,new.state,new.events))
            self.assertEqual(count,r.compare(old,new,changes))
            for key,blob in (("assembly",asm),("state",state),("events",events)):
                self.assertEqual(sum(count[key].values()),len(blob))
            self.assertEqual(count["assembly"]["fresh_body"],sum(len(f.body) for f in frags.values()))
            self.assertEqual(count["state"]["fresh_dump"],sum(len(f.dump) for f in frags.values()))

    def test_prefix_and_skipped_state(self):
        for i in (1,3,4):
            for field in ("next","next_uid","entry_nothrow","exit_nothrow","align_needed","preferred"):
                mutated=alter(self.b,i,field)
                b.layout(self.a.index,b.frames(mutated.state,len(mutated.assembly)),self.report)
                with self.subTest(i=i,field=field),self.assertRaisesRegex(ValueError,f"frame {i}: {field}"):
                    r.compare(self.a,mutated,self.report)

    def test_unrepresented_differences(self):
        variants=(alter(self.b,4,"payload"),replace(self.b,events=self.b.events.replace(b"span 1 1",b"span 1 2")),
                  replace(self.b,assembly=self.b.assembly.replace(b"$9",b"$8")),
                  replace(self.b,assembly=self.b.assembly.replace(b"probe",b"Probe")),
                  replace(self.b,state=self.b.state[:-1]))
        for new in variants:
            with self.assertRaises(ValueError):
                r.compare(self.a,new,self.report)

    def test_bad_fragment(self):
        f=r.extract(self.b,self.report)[1]
        for frags in ({},{2:f},{1:f,2:f},{1:replace(f,dump=b"")},
                      {1:replace(f,dump=b"1")},{1:replace(f,body=f.body[:-1])},
                      {1:replace(f,dump=b"456")},{1:replace(f,dump=f.dump+b"+")}):
            with self.assertRaises(ValueError):
                r.compare(self.a,self.b,self.report,frags)

    def test_stale_cuts(self):
        for key in ("old_cut","new_cut","through","first_skipped","checked_gap","omitted"):
            with self.subTest(key=key),self.assertRaises(ValueError):
                r.compare(self.a,self.b,{**self.report,key:self.report[key]+1})
        for key in ("start","end","trial_start","trial_end","size_new","size_old"):
            bad=deepcopy(self.report)
            bad["changes"][0][key]+=1
            with self.subTest(key=key),self.assertRaises(ValueError):
                r.compare(self.a,self.b,bad)

    def test_checkpoint_offsets_only(self):
        # Genuine historical metadata, no claim about the unavailable native state.
        ref=audit.reference()
        changes=ref["rounds"][0]["mapped"]["changes"]
        shifts=[]
        for c in changes:
            shifts.append(r.replacement(c,shifts[-1] if shifts else 0))
        self.assertEqual(shifts,[-18,-18])
        self.assertEqual(sum(c["size_new"] for c in changes),16984)
        self.assertEqual(sum(c["trial_end"]-c["trial_start"] for c in changes),17223)
        self.assertEqual(changes[1]["trial_end"],ref["after"]["value"]["mapped"]["changes"][0]["trial_end"]-18)

    def test_read_only_chain(self):
        fake=t.Chain("test_chain")
        fake.setUp()
        self.addCleanup(fake.doCleanups)
        docs=[dict(format=1,step=k,profile=fake.profile,rows={k:fake.stage(k)}) for k in "ABC"]
        def image():
            return {p:(p.stat().st_mtime_ns,p.read_bytes()) for p in fake.root.rglob("*") if p.is_file()}
        before=image()
        self.assertEqual(set(r.inspect(fake.root,t.INPUTS,docs)),{"B","C"})
        self.assertEqual(before,image())
        docs[-1]["rows"]["C"]["control_asm"]=docs[0]["rows"]["A"]["control_asm"]
        with self.assertRaises(ValueError):
            r.inspect(fake.root,t.INPUTS,docs)


if __name__=="__main__":
    main()
