# SPDX-License-Identifier: GPL-3.0-or-later
"""Neutral seed tests. No external compiler is needed for the policy tests."""
from contextlib import chdir
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import holdout as h
sys.path.insert(0,str(h.HERE.parent/"featureninja"))
from ninja_graph import Plan

OLD = b"#define QT_FEATURE_cobalt 1\n\n#define QT_FEATURE_teal -1\n#define QT_THREADSAFE_CLOEXEC 1\n"
OBJ = b"\x7fELF"+b"stand-in"*21


class Changes(unittest.TestCase):
    def test_arbitrary_key_and_direction(self):
        for key in (b"QT_FEATURE_cobalt",b"QT_FEATURE_teal"):
            changed = h.flip(OLD,key)
            self.assertEqual(h.classify(OLD,changed),("feature",key))
            self.assertEqual(h.classify(changed,OLD),("feature",key))
            self.assertEqual(h.flip(changed,key),OLD)
        self.assertEqual(h.classify(OLD,OLD),("unchanged",None))

    def test_no_partial_match(self):
        first = h.flip(OLD,"QT_FEATURE_teal")
        for bad in (first+b"\n",first[:-1],first.replace(b"\n",b"\r\n"),
                    h.flip(first,"QT_FEATURE_cobalt"),OLD.replace(b" 1\n",b" 0\n"),
                    OLD.replace(b"EXEC 1",b"EXEC -1"),OLD+b"#define QT_FEATURE_more 1\n",
                    first+b"// comment\n",first+first,first.replace(b"teal",b"x\x80")):
            self.assertEqual(h.classify(OLD,bad),("unsupported-edit",None))
        for key in ("QT_FEATURE_missing","QT_THREADSAFE_CLOEXEC","QT_FEATURE_teal\n"):
            with self.assertRaises(ValueError):
                h.flip(OLD,key)


class Group(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        here = chdir(temp.name)
        here.__enter__()
        self.addCleanup(here.__exit__,None,None,None)
        self.header = Path.cwd()/"custom-config.h"
        self.header.write_bytes(OLD)
        self.src = Path.cwd()/"untitled.cpp"
        self.src.write_text('#include "custom-config.h"\n')
        self.target = Path("CMakeFiles/demo.dir/untitled.cpp.o")
        env = dict(PATH="/usr/bin:/bin",LC_ALL="C",SOURCE_DATE_EPOCH="1750000000",TMPDIR=str(Path.cwd()))
        identities = {name:h.digest(name.encode()) for name in
                      ("base","trace","base_cc1plus","trace_cc1plus","assembler")}
        tool = SimpleNamespace(ref="control",trial="instrument",env=env,identities=identities)
        self.plan = plan = object.__new__(Plan)
        plan.tool,plan.flags,plan.header,plan.outputs = tool,h.FIXED,self.header,{self.src:self.target}
        self.cache = Path("neutral")
        self.dep = f"file.o: {self.src} {self.header}\n".encode()
        self.reference = {self.src.name:[h.digest(OBJ),h.digest(plan.target(self.src,self.dep,restore=True))]}

    def prepare(self,visits=1,sequence="d",err=b""):
        store = h.Store(self.cache,create=True)
        stat = self.header.stat()
        target = f"{stat.st_dev} {stat.st_ino}"
        events = [f"f {target} {len(OLD)}\n"]*visits
        Path("events").write_text("regions 1\n"+"".join(events)+f"end {visits} 0\n")
        sequence = [f"{k} {target} QT_FEATURE_cobalt\n" for k in sequence]
        sequence += [f"{k} {target} QT_FEATURE_teal\n" for k in "du"]
        Path("features.log").write_text("features 1\n"+"".join(sequence)+f"end {len(sequence)}\n")
        Path("search").write_bytes(b"\0".join([b"lookups 1",b"h"+bytes(self.src),
                                    b"h"+bytes(self.header),b"hoptional.h",b"end 3",b""]))
        store.publish(self.plan,self.src,(0,err,OBJ,self.dep),True)
        return store

    def commit(self,**kwargs):
        store = self.prepare(**kwargs)
        self.seal = store.seal(self.plan,[self.src],self.reference)
        self.header.write_bytes(h.flip(OLD,"QT_FEATURE_cobalt"))

    def lookup(self,frozen=True):
        store = h.Store(self.cache)
        result = h.lookup(store,self.plan,[self.src],self.seal,frozen=frozen)
        return result[self.src]

    def test_one_seed_many_unknown_edits(self):
        self.commit()
        self.assertEqual(self.lookup(),("feature",(h.digest(OBJ),self.dep)))
        self.header.write_bytes(h.flip(OLD,"QT_FEATURE_teal"))
        self.assertEqual(self.lookup(),("observed",None))
        self.header.write_bytes(OLD)
        self.assertEqual(self.lookup(),("unchanged",(h.digest(OBJ),self.dep)))
        self.header.write_bytes(OLD+b"// private edit\n")
        self.assertEqual(self.lookup(),("unsupported-edit",None))

    def test_dispatch_binds_file_and_never_overwrites_on_refusal(self):
        import run_holdout as r
        self.commit()
        self.plan.keys = {b"expected":self.src}
        self.target.parent.mkdir(parents=True)
        dep = r.g.depfile(self.target)
        self.target.write_bytes(b"previous")
        dep.write_bytes(b"previous dep")
        for key in ("QT_FEATURE_teal","QT_FEATURE_cobalt"):
            self.header.write_bytes(h.flip(OLD,key))
            stage = r.Requests(self.plan,h.Store(self.cache),{self.src:self.lookup()})
            with self.assertRaises(ValueError):
                stage.serve(b"different")
            if key.endswith("teal"):
                self.assertIs(stage.serve(b"expected"),False)
                self.assertEqual(self.target.read_bytes(),b"previous")
                self.assertEqual(dep.read_bytes(),b"previous dep")
            else:
                self.assertIsNone(stage.serve(b"expected"))
                self.assertEqual(self.target.read_bytes(),OBJ)
                self.assertEqual(dep.read_bytes(),self.plan.target(self.src,self.dep,restore=True))
            stage.finish()

    def test_prior_failure(self):
        self.commit(err=b"warning")
        self.assertEqual(self.lookup(),("unrecorded",None))

    def test_negative_and_source_revalidation(self):
        self.commit()
        Path("optional.h").touch()
        self.assertEqual(self.lookup(),("changed-input",None))
        Path("optional.h").unlink()
        self.assertEqual(self.lookup()[0],"feature")
        self.src.write_text("int other;")
        self.assertEqual(self.lookup(),("changed-input",None))

    def test_missing_history(self):
        self.commit(sequence="")
        self.assertEqual(self.lookup(),("definition-history",None))

    def test_duplicate_definition(self):
        self.commit(sequence="dd")
        self.assertEqual(self.lookup(),("definition-history",None))

    def test_repeated_header(self):
        self.commit(visits=2)
        self.assertEqual(self.lookup(),("visit-count",None))

    def test_tool_or_option_drift(self):
        self.commit()
        self.assertEqual(self.lookup(False),("unfrozen",None))
        self.plan.flags += ("-g3",)
        self.assertIsNone(self.lookup()[1])
        self.plan.flags = h.FIXED
        self.plan.tool.env["CPATH"] = "other"
        self.assertIsNone(self.lookup()[1])
        del self.plan.tool.env["CPATH"]
        self.plan.tool.identities["base"] = h.digest(b"another driver")
        self.assertEqual(self.lookup(),("unrecorded",None))

    def test_forged_seed_or_corrupt_output(self):
        self.commit()
        store = h.Store(self.cache)
        h.m.slots.shard(store.blobs,h.digest(OBJ)).write_bytes(b"broken")
        self.assertIsNone(self.lookup()[1])
        self.seal = h.digest(b"unrelated")
        self.assertEqual(self.lookup(),("unavailable",None))

    def test_no_publication_after_disagreement(self):
        store = self.prepare()
        self.reference[self.src.name][0] = h.digest(b"different")
        with self.assertRaises(ValueError):
            store.seal(self.plan,[self.src],self.reference)
        self.assertFalse((self.cache/"ready").exists())


if __name__=="__main__":
    unittest.main()
