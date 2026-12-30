#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Construct synthetic linked reports in memory. No Qt tree or compiler required."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import check_results as check
from check_results import bench, canonical, digest
from run import summary
import body_pair


def pin(s):
    return digest(s.encode())


def pack(prior):
    return gzip.compress(canonical(prior)+b"\n",mtime=0)


def fixture():
    """Use the published 46 source identities and create imaginary output hashes."""
    archived = bench.HERE.parent/"featuredates/mac.json.gz"
    raw = json.loads(gzip.decompress(archived.read_bytes()))
    names = dict(raw["context"]["sources"])
    names[bench.wide.MOC] = pin("aggregator")
    images = ("base","trace","base_cc1plus","trace_cc1plus","assembler")
    ctx = dict(kind="object",scripts=bench.m.pins(),skipped={},sources=names,
               actions={n:pin("command "+n) for n in names},mkspec=pin("platform"),
               images={n:pin(n) for n in images})
    rows = {}
    for i,n in enumerate(names):
        role = "candidate"
        if n in bench.CHANGED or n=="requestmodelnodepreviewimagecommand.cpp":
            role = "observed"
        if n in {"imagecontainer.cpp","valueschangedcommand.cpp","sharedmemory_unix.cpp"}:
            role = "visit-count"
        seq = {"candidate":"d","visit-count":"dd","observed":"du"}[role]
        if n=="sharedmemory_unix.cpp":
            seq = "ddu"
        initial = dict(status=0,diagnostics=pin(""),output=pin("A "+n),deps=pin("dep "+n))
        final = dict(initial,output=pin("B "+n)) if n in bench.CHANGED else initial.copy()
        hit = role=="candidate"
        rows[n] = dict(sequence=seq,visits=seq.count("d"),rule=role,decision=role,first=i%2==0,
                       initial=initial,initial_control=initial.copy(),final=final,reference=final.copy(),
                       compile_ns=10,fill_ns=2,control_ns=8,lookup_ns=2,restore_ns=1 if hit else 0,
                       rebuild_ns=0 if hit else 8,publish_ns=0 if hit else 1,total_ns=3 if hit else 11)
    tally = summary(rows)
    return dict(format=1,context=ctx,rows=rows,target=47,switch="datestring",summary=tally,
                header=[bench.m.slots.BEFORE,bench.m.slots.AFTER],setup_ns=1,reload_ns=1,
                with_setup_ns=tally["times"]["total_ns"]+2,blobs=1,blob_bytes=1)


def outcomes(prior):
    return {n:r["reference"].copy() for n,r in prior["rows"].items()}


def sample(prior,body=False,rounds=2,reverse=False):
    source = Path(bench.__file__).read_bytes()
    first = ["batch","gcc"] if reverse else ["gcc","batch"]
    data = dict(format=1 if body else 2,parent=digest(pack(prior)),scripts=bench.m.scripts(),
                main=digest(bench.MAIN),measurement=digest(source),reverse=reverse,
                order=[first[:] if i%2==0 else first[::-1] for i in range(rounds)],runs=[])
    products = outcomes(prior)
    names = sorted(set(products)-{bench.wide.MOC})+[bench.wide.MOC]
    member_list = "".join(name.removesuffix(".cpp")+".o\n" for name in names)
    results = dict(members=pin(member_list),products=digest(canonical(products)),
                   archive=pin("before archive"),app=pin("before app"))
    def row(hits,elapsed):
        return dict(results,setup_lookup_ns=1,compile_restore_ns=elapsed,
                    archive_ns=2,link_ns=3,total_ns=elapsed+6,hits=hits)
    if body:
        data.update(benchmark=digest(source),measurement=digest(Path(body_pair.__file__).read_bytes()),
                    counts=[1,7],edit=dict(check.EDIT),previous=row(41,44))
        products[body_pair.BODY]["output"] = pin("edited object")
        results.update(edited=pin("edited object"),products=digest(canonical(products)),
                       archive=pin("after archive"),app=pin("after app"))
    for i in range(rounds):
        data["runs"].append(dict(gcc=row(0,14+2*i),batch=row(41,4+i)))
    return data


class Reports(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.parent = self.root/"parent.json.gz"
        self.prior = fixture()
        self.parent.write_bytes(pack(self.prior))

    def reject(self,data):
        with self.assertRaises(ValueError):
            check.validate(data,self.parent)

    def test_formats_orders_and_clocks(self):
        for body in (False,True):
            for reverse in (False,True):
                for count in ((2,4) if body else (1,2,4)):
                    data = sample(self.prior,body,count,reverse)
                    result = check.validate(data,self.parent)
                    self.assertTrue(result["parent_checked"])
                    self.assertEqual(result["pairs"],count)
                    self.assertEqual(result["median_ns"],dict(gcc=19+count,batch=9.5+count/2))
                    self.assertEqual(result["paired_gcc_over_batch"],2)
                    self.assertEqual(result["batch_lower"],count)

    def test_automatic_parent_and_explicit_override(self):
        path = self.root/"body.json"
        report = sample(self.prior,True)
        path.write_bytes(canonical(report)+b"\n")
        self.assertFalse(check.check(path)["parent_checked"])
        sibling = path.with_suffix(".parent.json.gz")
        sibling.write_bytes(self.parent.read_bytes())
        self.assertTrue(check.check(path)["parent_checked"])
        sibling.write_bytes(b"different")
        with self.assertRaisesRegex(ValueError,"wrong parent"):
            check.check(path)
        self.assertTrue(check.check(path,self.parent)["parent_checked"])

    def test_duplicate_json_key_and_bad_envelope(self):
        for bad in (b'{"runs":[],"runs":[]}',b'{"nested":{"x":0,"x":1}}',b'[]'):
            with self.assertRaises(ValueError):
                check.decode(bad)
        for attr,value in (("format",True),("format",3),("reverse",0),("extra","unexpected")):
            changed = sample(self.prior,True)
            changed[attr] = value
            self.reject(changed)

    def test_script_consumer_and_input_hashes(self):
        for body in (False,True):
            for field in (("parent","measurement","main","benchmark") if body else
                          ("parent","measurement","main")):
                data = sample(self.prior,body)
                data[field] = pin("other")
                self.reject(data)
        data = sample(self.prior)
        data["scripts"]["shared"] = pin("older inspector")
        self.reject(data)
        for field in ("before","after","name"):
            data = sample(self.prior,True)
            data["edit"][field] = pin("other")
            self.reject(data)

    def test_schedule_and_denominators(self):
        for body,count in ((True,1),(False,3),(True,0)):
            self.reject(sample(self.prior,body,count))
        for key in ("reverse","order","pair","hits"):
            data = sample(self.prior)
            if key=="reverse":
                data["reverse"] = True
            elif key=="order":
                data["order"][1].reverse()
            elif key=="pair":
                del data["runs"][0]["batch"]
            else:
                data["runs"][0]["gcc"]["hits"] = False
            self.reject(data)

    def test_reject_time_manipulation_including_previous(self):
        for section in ("previous","batch","gcc"):
            for key in (*check.PHASES,"total_ns"):
                data = sample(self.prior,True)
                row = data["previous"] if section=="previous" else data["runs"][1][section]
                row[key] += 1
                self.reject(data)
        for value in (0,-1,False,2.0):
            data = sample(self.prior)
            row = data["runs"][1]["gcc"]
            row["archive_ns"] = value
            row["total_ns"] = sum(row[k] for k in check.PHASES)
            self.reject(data)

    def test_wrong_counts_or_baseline(self):
        for counts in ([1,1],[7,1],[True,7],[1,7.0]):
            data = sample(self.prior,True)
            data["counts"] = counts
            self.reject(data)
        for field in (*check.OUTPUTS,"hits"):
            data = sample(self.prior,True)
            data["previous"][field] = 40 if field=="hits" else data["runs"][0]["batch"][field]
            if field=="members":
                data["previous"][field] = pin("missing member")
            self.reject(data)

    def test_changed_across_sides_or_rounds(self):
        for key in (*check.OUTPUTS,"edited"):
            for both in (True,False):
                data = sample(self.prior,True)
                for side in (("batch","gcc") if both else ("batch",)):
                    data["runs"][1][side][key] = pin("other file")
                self.reject(data)
        for body in (False,True):
            data = sample(self.prior,body)
            for p in data["runs"]:
                for row in p.values():
                    row["members"] = pin("same wrong list")
            self.reject(data)

    def test_extra_edited_input_or_unexpected_depfile(self):
        for name,field in ((body_pair.BODY,"deps"),("changestatecommand.cpp","output"),
                           ("imagecontainer.cpp","deps")):
            data = sample(self.prior,True)
            expected = outcomes(self.prior)
            expected[body_pair.BODY]["output"] = data["runs"][0]["gcc"]["edited"]
            expected[name][field] = pin("unexpected change")
            for pair in data["runs"]:
                for row in pair.values():
                    row["products"] = digest(canonical(expected))
            self.reject(data)

    def test_unchanged_object_or_wrong_product_despite_matching_sides(self):
        for body in (False,True):
            data = sample(self.prior,body)
            for pair in data["runs"]:
                for row in pair.values():
                    if body:
                        row["edited"] = self.prior["rows"][body_pair.BODY]["final"]["output"]
                    else:
                        row["products"] = pin("same wrong aggregate")
            self.reject(data)

    def test_other_parent_even_with_matching_digest(self):
        for item in ("source","decision","deps","product"):
            prior = deepcopy(self.prior)
            data = sample(prior)
            if item=="source":
                prior["context"]["sources"][body_pair.BODY] = pin("other source")
            elif item=="decision":
                prior["summary"]["decisions"]["candidate"] += 1
            else:
                row = prior["rows"][body_pair.BODY]
                field = "deps" if item=="deps" else "output"
                row["final"][field] = row["reference"][field] = pin("wrong bytes")
                prior["summary"] = summary(prior["rows"])
            raw = pack(prior)
            self.parent.write_bytes(raw)
            data["parent"] = digest(raw)
            self.reject(data)

    def test_reject_wrong_source_tree(self):
        (self.root/"QmlPuppetCommunication.cmake").write_bytes(b"unrelated")
        with self.assertRaisesRegex(ValueError,"configuration"):
            check.validate(sample(self.prior),self.parent,self.root)


if __name__=="__main__":
    unittest.main()
