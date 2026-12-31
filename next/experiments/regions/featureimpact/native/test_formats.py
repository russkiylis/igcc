# SPDX-License-Identifier: GPL-3.0-or-later
"""Round trip a private synthetic study in both formats, with no child processes."""
from pathlib import Path
import shlex
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import audit
from selective import canonical,digest,h
from test_members import HEAD,record
import test_selective as sample


class Reports(unittest.TestCase):
    def setUp(self):
        f = sample.Replay()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.plan = test = f.plan
        self.sources = sources = f.sources[2:]
        self.checker = Path("checker")
        launcher = Path("launcher")
        for path in (self.checker,launcher,audit.g.PROBE,audit.g.APP):
            path.write_bytes(path.name.encode())

        # Preserve four distinct real command keys and all of their blobs.
        store = h.Store(Path("neutral"),create=True)
        state = f.store.load()
        rows,ar,commands,accepted = [],[],{},{}
        records = {}
        for i,src in enumerate(sources):
            cmd = h.action(test,src)
            entry = records[cmd] = state["entries"][cmd]
            for key in entry["parts"].values():
                self.assertEqual(store.put(f.store.get(key)),key)
            args = [test.tool.ref,*test.flags,"-o",str(test.outputs[src]),"-c",str(src)]
            rows.append(dict(command=shlex.join(args),file=str(src),directory=str(Path.cwd())))
            pairs = [test.command(src,False),test.command(src,True),test.env(src,True)]
            commands[src.name] = pairs
            obj = test.outputs[src]
            obj.parent.mkdir(parents=True,exist_ok=True)
            obj.write_bytes(store.get(entry["parts"]["product"]))
            dep = store.get(entry["parts"]["dep"])
            audit.g.depfile(obj).write_bytes(test.target(src,dep,restore=True))
            ar.append(record(obj.name.encode()+b"/",obj.read_bytes()))
            if i<2:
                accepted[src] = entry["parts"]["product"],dep
        state["entries"] = records
        store.commit(state)
        self.receipt = audit.verify.receipt(accepted)
        audit.g.DB.write_bytes(canonical(rows))
        audit.g.ARCHIVE.write_bytes(HEAD+b"".join(ar))
        identity = digest(canonical([dict(kind="object",skipped={}),commands,test.tool.env,
                                     digest(launcher.read_bytes()),digest(audit.g.PROBE.read_bytes())]))
        generation = digest(canonical(state))
        with patch.object(audit.index,"signature",return_value=digest(b"stand-in")):
            anchor,count = audit.index.build(store,test,sources,generation,self.checker,frozen=True)

        def step(side):
            hits = 2 if side in ("batch","index") else 0
            row = dict(stage=side,edges=4,hits=hits,compiled=4-hits,noop=True,link_deps=1,setup_ns=3,
                       ninja_ns=5,total_ns=8,lookup_ns=int(hits>0),outputs=digest(b"control"))
            if side=="index":
                row.update(memory_bytes=100,attempted=True)
            else:
                row.update(rules=dict(feature=2,observed=1,**{"visit-count":1}) if hits else {})
            return row
        pair = {side:step(side) for side in audit.verify.SIDES}
        self.doc = dict(format=2,reference=audit.verify.old.measurement(),identity=identity,
                        generation=generation,anchor=anchor,paths=count,jobs=2,seal_ns=3,index_ns=4,
                        seed=step("seed"),control=step("control"),
                        edits=[dict(edit="QT_FEATURE_one",checked=2,changed=False,pairs=[pair])])
        self.args = SimpleNamespace(launcher=launcher,checker=None)

    def inspect(self):
        Path("group.json").write_bytes(canonical(self.doc)+b"\n")
        ctx = dict(kind="object",skipped={},actions={})
        with patch.object(h.j,"configure",return_value=(self.plan,self.sources,ctx)), \
             patch("subprocess.run",side_effect=AssertionError):
            return audit.audit(self.args)

    def test_receipts(self):
        legacy = self.inspect()
        self.assertEqual(legacy[:2],[4,4])
        self.assertEqual(legacy[-3:],[[[2,[[0,1],[1,4],[2,1]]]],2,4])
        self.args.checker = self.checker
        with self.assertRaises(ValueError):
            self.inspect()
        self.doc.update(format=3,source=audit.verify.source(self.checker))
        case = self.doc["edits"][0]
        case.update(orders=[audit.verify.order(0)],restored=[self.receipt],expected=self.receipt)
        self.assertEqual(self.inspect(),legacy)
        forged = digest(b"same count, different payload")
        case.update(restored=[forged],expected=forged)
        with self.assertRaisesRegex(ValueError,"different saved decisions"):
            self.inspect()


if __name__=="__main__":
    unittest.main()
