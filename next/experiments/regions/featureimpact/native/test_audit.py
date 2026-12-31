# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise only disposable synthetic data. Do not invoke the compiler or Ninja."""
from itertools import combinations
import json
from pathlib import Path
import shlex
import unittest
from unittest.mock import patch

import audit
from selective import Index,canonical,digest,h
import test_selective as sample
from test_members import HEAD,record


class Checks(unittest.TestCase):
    def setUp(self):
        self.example = f = sample.Replay()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.idx,self.slots,self.expected = audit.payloads(f.store,f.plan,f.sources,f.seal)

    def test_projection_does_not_write(self):
        f = self.example
        before = {p:p.read_bytes() for p in Path.cwd().rglob("*") if p.is_file()}
        entries = f.store.load()["entries"]
        for key,want in (("touch",range(6)),("QT_FEATURE_one",[0,1,2,3]),
                         ("QT_FEATURE_two",[1,2,3,4])):
            mask,hits = audit.project(f.store,self.idx,self.slots,entries,key)
            expect = {f.sources[i]:self.expected[f.sources[i]] for i in want}
            self.assertEqual(hits,expect)
            counts = audit.Counter(len(set(hits)-set(pair)) for pair in combinations(f.sources,2))
            self.assertEqual(audit.pair_counts(self.idx,mask,f.sources),[list(x) for x in sorted(counts.items())])
        self.assertEqual({p:p.read_bytes() for p in Path.cwd().rglob("*") if p.is_file()},before)

    def test_final_files_and_wrong_payload(self):
        f = self.example
        for src,(pin,dep) in self.expected.items():
            obj = f.plan.outputs[src]
            obj.parent.mkdir(parents=True,exist_ok=True)
            obj.write_bytes(f.store.get(pin))
            audit.g.depfile(obj).write_bytes(f.plan.target(src,dep,restore=True))
        self.assertEqual(audit.artifacts(f.plan,f.sources,self.expected),len(f.sources))
        members = [record(f.plan.outputs[s].name.encode()+b"/",f.plan.outputs[s].read_bytes())
                   for s in f.sources]
        audit.g.ARCHIVE.write_bytes(HEAD+b"".join(members))
        self.assertEqual(audit.archive(f.plan,f.sources),len(f.sources))
        audit.g.ARCHIVE.write_bytes(HEAD+b"".join(reversed(members)))
        with self.assertRaises(ValueError):
            audit.archive(f.plan,f.sources)
        obj.write_bytes(b"\x7fELFunrelated")
        with self.assertRaises(ValueError):
            audit.artifacts(f.plan,f.sources,self.expected)

    def test_plan_uses_only_the_database(self):
        f = self.example
        rows = []
        for s in f.sources:
            args = [f.plan.tool.ref,*f.plan.flags,"-o",str(f.plan.outputs[s]),"-c",str(s)]
            rows.append(dict(command=shlex.join(args),file=str(s),directory=str(Path.cwd())))
        audit.g.DB.write_text(json.dumps(rows))
        with patch("subprocess.run",side_effect=AssertionError):
            plan = audit.plan_for(f.plan,f.sources)
            self.assertEqual([h.action(plan,s) for s in f.sources],[h.action(f.plan,s) for s in f.sources])
            rows[0]["command"] += " -g3"
            audit.g.DB.write_text(json.dumps(rows))
            with self.assertRaises(ValueError):
                audit.plan_for(f.plan,f.sources)

    def test_bundle_binds_each_payload_and_decision(self):
        f = self.example
        # Only the absolute-search commands meet the original packed index contract.
        entries = {k:v for k,v in f.store.load()["entries"].items() if self.slots[k] in f.sources[2:]}
        idx = Index(f.store,f.header,entries,frozen=True)
        table = {}
        for i,(cmd,(pin,dep)) in enumerate(idx.payloads.items()):
            enabled = sorted(k.decode() for k,mask in idx.features.items() if mask&(1<<i))
            table[cmd] = [pin,digest(dep),enabled]
        checker = Path("tool")
        checker.write_bytes(b"not executable")
        bundle = dict(kind=audit.index.KIND,generation=f.seal,selected=f.store.put(sample.OLD),
                      checker=digest(checker.read_bytes()),
                      request=f.store.put(audit.index.packed(f.header,idx.owners)),entries=table)

        def check():
            report = dict(anchor=f.store.put(canonical(bundle)),generation=f.seal)
            audit.verify_bundle(f.store,report,idx)
            audit.verify_bundle(f.store,report,idx,checker)

        check()
        checker.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            check()
        checker.write_bytes(b"not executable")
        table[cmd][2].append("QT_FEATURE_extra")
        with self.assertRaises(ValueError):
            check()


if __name__=="__main__":
    unittest.main()
