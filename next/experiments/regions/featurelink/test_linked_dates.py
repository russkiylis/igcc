#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline refusal and rollback tests for the original 47-unit datestring run."""
from contextlib import chdir, redirect_stdout
from copy import deepcopy
import gzip
from io import StringIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import linked_dates as linked
from run import summary

SCRATCH = ("file.o","file.d",*linked.native.LOGS)
FIELDS = ("products","members","archive","app")
PHASES = ("setup_lookup_ns","compile_restore_ns","archive_ns","link_ns")


def pin(name):
    return linked.digest(name.encode())


def pair():
    hashes = {k:pin(k) for k in FIELDS}
    return {name:dict(hashes,setup_lookup_ns=1,compile_restore_ns=elapsed,
                      archive_ns=2,link_ns=3,total_ns=elapsed+6,hits=hits)
            for name,elapsed,hits in (("gcc",14,0),("batch",4,41))}


def generation():
    """An in-memory test fixture, with no external reports or compiler outputs."""
    observed = {"inputeventcommand.cpp","nodeinstanceserverinterface.cpp",
                "requestmodelnodepreviewimagecommand.cpp"}
    repeated = {"sharedmemory_unix.cpp","imagecontainer.cpp","valueschangedcommand.cpp"}
    fixed = linked.m.slots.PINS["units"]
    names = set(fixed)|observed|repeated|{"mocs_compilation.cpp"}
    names.update(f"unit{i}.cpp" for i in range(47-len(names)))
    context = dict(kind="object",scripts=linked.m.pins(),skipped={},mkspec=pin("mkspec"),
                   sources={n:fixed[n]["source"] if n in fixed else pin(n) for n in names},
                   actions={n:pin("command "+n) for n in names},
                   images={n:pin(n) for n in ("base","trace","base_cc1plus","trace_cc1plus","assembler")})
    old = dict(format=1,context=deepcopy(context),rows={},
               lookup={action:pin("slot "+action) for action in context["actions"].values()})
    rows = {}
    for i,name in enumerate(sorted(names)):
        hit = name not in observed|repeated
        reason = "candidate" if hit else ("observed" if name in observed else "visit-count")
        seq = "d" if hit else ("du" if name in observed else "dd")
        if name=="sharedmemory_unix.cpp":
            seq = "ddu"
        start = dict(status=0,diagnostics=pin(""),output=pin("before "+name),deps=pin("deps "+name))
        end = dict(start)
        if name in linked.CHANGED:
            end["output"] = pin("after "+name)
        seed = dict(sequence=seq,visits=seq.count("d"),rule=reason,initial=start,
                    initial_control=dict(start),compile_ns=10,fill_ns=2)
        old["rows"][name] = deepcopy(seed)
        rows[name] = dict(seed,decision=reason,first=i%2==0,final=end,reference=end.copy(),
                          lookup_ns=1,control_ns=8,restore_ns=2 if hit else 0,
                          rebuild_ns=0 if hit else 10,publish_ns=0 if hit else 2,total_ns=3 if hit else 13)
    tally = summary(rows)
    prior = dict(format=1,context=context,rows=rows,target=47,switch="datestring",summary=tally,
                 header=[linked.m.slots.BEFORE,linked.m.slots.AFTER],setup_ns=1,reload_ns=1,
                 with_setup_ns=tally["times"]["total_ns"]+2,blobs=1,blob_bytes=1)
    return prior,old


class Temporary(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(chdir(folder))
        self.work = Path.cwd()
        self.tmp = self.work/"save"
        self.tmp.mkdir(mode=0o700)


class Scratch(Temporary):
    def test_full_roundtrip(self):
        before = {}
        for name in SCRATCH:
            p = Path(name)
            p.write_bytes(name.encode())
            p.chmod(0o600)
            before[name] = (p.stat().st_ino,p.stat().st_mode,p.read_bytes())
        with linked.scratch(self.tmp):
            for name in SCRATCH:
                self.assertFalse(Path(name).exists())
                Path(name).write_bytes(b"new")
        for name in SCRATCH:
            p = Path(name)
            self.assertEqual((p.stat().st_ino,p.stat().st_mode,p.read_bytes()),before[name])
        self.assertEqual(list(self.tmp.iterdir()),[])

    def test_failed_tool_restores_old_and_removes_new(self):
        kept = {SCRATCH[0],SCRATCH[-1],"unrelated"}
        for name in kept:
            Path(name).write_bytes(b"old")
        with self.assertRaisesRegex(RuntimeError,"stopped"):
            with linked.scratch(self.tmp):
                for name in SCRATCH:
                    Path(name).write_bytes(b"new")
                raise RuntimeError("stopped")
        self.assertEqual({p.name:p.read_bytes() for p in self.work.iterdir() if p.is_file()},
                         {name:b"old" for name in kept})

    def test_unexpected_directory_does_not_destroy_backups(self):
        for name in SCRATCH:
            Path(name).write_bytes(name.encode())
        with self.assertRaisesRegex(RuntimeError,"tool failed"):
            with linked.scratch(self.tmp):
                Path(SCRATCH[0]).mkdir()
                (Path(SCRATCH[0])/"unexpected").touch()
                raise RuntimeError("tool failed")
        for name in SCRATCH:
            self.assertEqual(Path(name).read_bytes(),name.encode())

    def test_nonprivate_last_entry_fails_without_partial_rename(self):
        old = Path(SCRATCH[0])
        old.write_bytes(b"keep")
        actual = Path("untouched")
        actual.write_bytes(b"outside")
        invalid = Path(SCRATCH[-1])
        for kind in ("directory","symlink","broken","hardlink"):
            with self.subTest(kind=kind):
                if kind=="directory":
                    invalid.mkdir()
                elif kind=="hardlink":
                    invalid.hardlink_to(actual)
                else:
                    invalid.symlink_to(actual if kind=="symlink" else "missing")
                with self.assertRaises(ValueError):
                    with linked.scratch(self.tmp):
                        self.fail("entered with nonprivate scratch")
                self.assertEqual(old.read_bytes(),b"keep")
                self.assertEqual(actual.read_bytes(),b"outside")
                self.assertFalse(any(self.tmp.iterdir()))
                if kind=="directory":
                    invalid.rmdir()
                else:
                    self.assertEqual(invalid.is_symlink(),kind!="hardlink")
                    invalid.unlink()


class Pair(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(linked.validate(pair()),2)

    def test_missing_or_extra_side(self):
        p = pair()
        with self.assertRaises(ValueError):
            linked.validate({"gcc":p["gcc"]})
        with self.assertRaises(ValueError):
            linked.validate(dict(p,unused=p["gcc"]))

    def test_malformed_or_unequal_output(self):
        for key in FIELDS:
            with self.subTest(key=key):
                p = pair()
                p["batch"][key] = pin("different")
                with self.assertRaises(ValueError):
                    linked.validate(p)
                p["batch"][key] = p["gcc"][key] = "0"*63
                with self.assertRaises(ValueError):
                    linked.validate(p)

    def test_hit_counts(self):
        for side,bad in (("gcc",1),("batch",40),("batch",42),("gcc",False),
                         ("gcc",0.0),("batch",41.0)):
            with self.subTest(side=side,bad=bad):
                p = pair()
                p[side]["hits"] = bad
                with self.assertRaises(ValueError):
                    linked.validate(p)

    def test_complete_positive_times(self):
        for key in PHASES:
            for value in (0,-1,True,1.0):
                with self.subTest(phase=key,value=value):
                    p = pair()
                    row = p["batch"]
                    row[key] = value
                    row["total_ns"] = sum(row[k] for k in PHASES)
                    with self.assertRaises(ValueError):
                        linked.validate(p)
        p = pair()
        p["gcc"]["total_ns"] -= 1
        with self.assertRaises(ValueError):
            linked.validate(p)

    def test_exit_status_diagnostics_and_exact_stdout(self):
        for status,stdout,stderr in ((1,b"ok\n",b""),(0,b"ok\n",b"warning"),(0,b"ok",b"")):
            with self.subTest(status=status,stdout=stdout,stderr=stderr):
                result = subprocess.CompletedProcess(["fixture"],status,stdout,stderr)
                with patch.object(linked.subprocess,"run",return_value=result),self.assertRaises(ValueError):
                    linked.command({},["fixture"],b"ok\n")


class Products(Temporary):
    def edited_result(self,output,dep):
        src = Path("commands/inputeventcommand.cpp")
        expected_dep = b"file.o: commands/inputeventcommand.cpp common.h\n"
        initial = linked.wide.identity((0,b"",b"original",expected_dep))
        rows = {src.name:dict(final=initial,reference=initial.copy())}
        (self.tmp/"inputeventcommand.o").write_bytes(output)
        (self.tmp/"inputeventcommand.d").write_bytes(expected_dep if dep is None else dep)
        return linked.products(self.tmp,[src],rows,edit_name=src.name)[src.name]

    def test_edit_requires_unchanged_depfile(self):
        self.assertEqual(self.edited_result(b"edited",None)["output"],pin("edited"))
        with self.assertRaises(ValueError):
            self.edited_result(b"edited",b"file.o: commands/inputeventcommand.cpp extra.h\n")

    def test_edit_requires_changed_object(self):
        with self.assertRaises(ValueError):
            self.edited_result(b"original",None)

    def test_reject_stale_object_depfile_or_reference(self):
        s = Path("commands/a.cpp")
        obj,dep = self.tmp/"a.o",self.tmp/"a.d"
        obj.write_bytes(b"object")
        dep.write_bytes(b"file.o: commands/a.cpp\n")
        identity = linked.wide.identity((0,b"",obj.read_bytes(),dep.read_bytes()))
        rows = {s.name:dict(final=identity,reference=identity.copy())}
        self.assertEqual(linked.products(self.tmp,[s],rows),{s.name:identity})
        for p in (obj,dep):
            old = p.read_bytes()
            p.write_bytes(b"other")
            with self.assertRaises(ValueError):
                linked.products(self.tmp,[s],rows)
            p.write_bytes(old)
        rows[s.name]["reference"]["output"] = pin("stale")
        with self.assertRaises(ValueError):
            linked.products(self.tmp,[s],rows)

    def test_duplicate_or_incomplete_object_list(self):
        src = [Path(f"commands/f{i}.cpp") for i in range(46)]
        for sources in (src,src+[Path("other/f1.cpp")]):
            with self.subTest(size=len(sources)),TemporaryDirectory() as folder:
                with self.assertRaisesRegex(ValueError,"object list"):
                    linked.execute(None,None,sources,"gcc",Path(folder),None,{})

    def test_different_source_tree_before_compiler(self):
        raw = gzip.compress(linked.canonical(generation()[0]))
        Path("report.json.gz").write_bytes(raw)
        (self.tmp/"QmlPuppetCommunication.cmake").write_bytes(b"different library")
        with patch.object(linked,"command",side_effect=AssertionError("started tool")), \
             patch.object(linked,"configure",side_effect=AssertionError("constructed commands")):
            with self.assertRaisesRegex(ValueError,"configuration"):
                linked.launch(SimpleNamespace(source=self.tmp,work=self.work))

    def test_same_basename_from_different_directory(self):
        prior,old = generation()
        context = prior["context"]
        files = [Path("real")/name for name in prior["rows"]]
        different = [Path("other")/files[0].name,*files[1:]]
        with patch.object(linked,"configure",return_value=(None,different,context)), \
             patch.object(linked,"Slots") as cache, \
             patch.object(linked.m,"replay",side_effect=AssertionError("started lookup")):
            cache.return_value.load.return_value = old
            with self.assertRaisesRegex(ValueError,"generation changed"):
                linked.execute(None,None,files,"batch",self.tmp,None,prior)

    def test_warning_or_failure_stops_before_archiving(self):
        prior,_ = generation()
        files = [Path("real")/name for name in prior["rows"]]
        test = SimpleNamespace(clear=lambda:None)
        for status in ((0,b"warning"),(1,b"")):
            with self.subTest(status=status),TemporaryDirectory() as root, \
                 patch.object(linked.wide,"compile_one",return_value=status), \
                 patch.object(linked,"link",side_effect=AssertionError("called linker")):
                with self.assertRaisesRegex(ValueError,"non-clean"):
                    linked.execute(None,test,files,"gcc",Path(root),None,prior)


class Generation(unittest.TestCase):
    def test_valid_parent(self):
        prior,old = generation()
        linked.m.validate_dates(prior)
        linked.validate_parent(prior,old)

    def test_wrong_context_or_command_index(self):
        for problem in ("context","unit","missing","extra","invalid"):
            prior,old = generation()
            index = old["lookup"]
            action = next(iter(index))
            if problem=="context":
                old["context"]["sources"]["inputeventcommand.cpp"] = pin("wrong source")
            elif problem=="unit":
                old["rows"].pop("mocs_compilation.cpp")
            elif problem=="missing":
                index.pop(action)
            elif problem=="extra":
                index[pin("another command")] = pin("slot")
            else:
                index[action] = "invalid"
            with self.subTest(problem=problem),self.assertRaises(ValueError):
                linked.validate_parent(prior,old)

    def test_seed_must_be_complete_and_identical(self):
        prior,old = generation()
        key = "inputeventcommand.cpp"
        for field in old["rows"][key]:
            changed = deepcopy(old)
            del changed["rows"][key][field]
            with self.subTest(missing=field),self.assertRaises(ValueError):
                linked.validate_parent(prior,changed)
        for value in ({},{"rule":"candidate"},{"visits":True},{"compile_ns":11},
                      {"initial":{}},{"extra":42}):
            changed = deepcopy(old)
            if value:
                changed["rows"][key].update(value)
            else:
                changed["rows"][key].clear()
            with self.subTest(change=value),self.assertRaises(ValueError):
                linked.validate_parent(prior,changed)

    def test_wrong_edit_or_decision_count(self):
        for problem in ("count","decision","product","deps","clean"):
            prior,old = generation()
            s = prior["summary"]
            if problem=="count":
                s["decisions"]["candidate"] -= 1
            elif problem=="decision":
                prior["rows"]["inputeventcommand.cpp"]["decision"] = "candidate"
            elif problem=="product":
                s["changed_products"] = ["inputeventcommand.cpp","another.cpp"]
            elif problem=="deps":
                s["changed_deps"] = ["inputeventcommand.cpp"]
            else:
                s["clean"] = 46
            with self.subTest(problem=problem),self.assertRaises(ValueError):
                linked.validate_parent(prior,old)


class Schedule(Temporary):
    def simulate(self,reverse=False,drift=False):
        """Exercise report serialization and order without launching any compiler."""
        prior,old = generation()
        Path("report.json.gz").write_bytes(gzip.compress(linked.canonical(prior)))
        header = self.tmp/"header"
        header.write_bytes(b"fixture")
        base = SimpleNamespace(header=header,flags=(),tool=SimpleNamespace(ref="fixture",env={}))
        args = SimpleNamespace(work=self.work,source=self.tmp,pairs=2,reverse=reverse)
        calls = []
        def execute(a,tool,sources,side,root,main,data,edit=None):
            self.assertIsNone(edit)
            calls.append(side)
            row = pair()[side]
            if drift and len(calls)>2:
                row["app"] = pin("different across rounds")
            return row
        original = linked.m.validate_dates
        configured = base,list(prior["rows"]),prior["context"]
        with patch.object(linked.m,"validate_dates",side_effect=lambda d,src:original(d)), \
             patch.object(linked,"configure",return_value=configured), \
             patch.object(linked,"AFTER",pin("fixture")),patch.object(linked,"Slots") as cache, \
             patch.object(linked,"command"),patch.object(linked,"execute",side_effect=execute), \
             redirect_stdout(StringIO()):
            cache.return_value.load.return_value = old
            result = json.loads(linked.canonical(linked.launch(args)))
        return result,calls

    def test_order_survives_canonical_json(self):
        for reverse in (False,True):
            rows,calls = self.simulate(reverse)
            first = ["batch","gcc"] if reverse else ["gcc","batch"]
            self.assertEqual(calls,first+first[::-1])
            self.assertEqual(rows["order"],[first,first[::-1]])
            self.assertIs(rows["reverse"],reverse)
            self.assertEqual(len(rows["runs"]),2)

    def test_pairwise_equality_cannot_hide_cross_round_drift(self):
        with self.assertRaisesRegex(ValueError,"changed output across rounds"):
            self.simulate(drift=True)


if __name__=="__main__":
    unittest.main()
