# SPDX-License-Identifier: GPL-3.0-or-later
"""Tiny local jobs and synthetic reports. No GCC binary, system Qt or SSH required."""
from contextlib import chdir
from copy import deepcopy
import gzip
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import jobs as j
import critical
import parallel as p
import verify_parallel as v


def tag(value):
    return j.digest(value.encode())


# Emit the smallest possible stand-in for each job. The time is deliberately
# spent waiting so this exercises the real process scheduler without CPU work.
EMIT = r"""
from pathlib import Path
import os, sys, time
args = sys.argv[1:]
src = args[-3]
obj = args[-1]
assert obj == args[args.index('-MT')+1]
time.sleep(.08)
Path(obj).write_bytes(b'\x7fELF'+src.encode())
Path(args[args.index('-MF')+1]).write_text(obj+': '+src+' \\\n demo.h\n')
for key in ('IGCC_EXPERIMENT_REGIONS','IGCC_EXPERIMENT_SEARCH','IGCC_EXPERIMENT_FEATURES'):
    if key in os.environ:
        Path(os.environ[key]).write_text(src)
"""


def small_plan():
    base = object.__new__(j.native.Test)
    base.flags = ("-I","-B","-c",EMIT)
    base.output = Path("file.o")
    base.header = Path("demo.h")
    base.tool = SimpleNamespace(cross=False,ref=sys.executable,trial=sys.executable,env={},
                                identities={"base":"stub","trace":"stub"})
    return j.Plan(base)


def exercise(folder):
    with chdir(folder):
        sources = [Path(f"job{i}.cpp") for i in range(5)]
        plan = small_plan()
        group,_,_ = j.build(plan,sources,2)
        j.need(group["peak"]==2 and len(group["intervals"])==5,"expected two jobs")
        ids = j.manifest(sources)
        j.OBJ.rename(Path("ordinary"))
        hits = {}
        seen = set()

        def save(test,src,data,seed):
            j.need(test is plan and not seed, "missing instrumentation")
            j.need(data[:2]==(0,b"") and data[3].startswith(j.PREFIX),"bad metadata")
            for path in j.native.LOGS:
                j.need(Path(path).read_text()==str(src),"crossed log streams")
            seen.add(src)
            return j.digest(data[2]),{"rule":"observed"}

        for s in sources[2:]:
            raw = (Path("ordinary")/j.member(s).with_suffix(".d").name).read_bytes()
            hits[s] = (s,j.dep_target(s,raw,restore=False))
        old = SimpleNamespace(get=lambda src:b"\x7fELF"+str(src).encode())
        group,pins,rules = j.build(plan,sources,2,hits=hits,old=old,new=SimpleNamespace(publish=save))
        j.need(group["peak"]==2 and len(group["intervals"])==len(rules)==len(pins)==2,
               "bad miss schedule")
        j.need(seen==set(sources[:2]) and j.manifest(sources)==ids,"wrong products")
        j.compare_directories(Path("ordinary"),j.OBJ)
        j.need(not any(Path(k).exists() for k in j.native.LOGS), "serial scratch left behind")


def spans(names,n):
    return dict(peak=min(len(names),n),
                intervals={name:[i//n*4,(i//n+1)*4] for i,name in enumerate(names)})


def example():
    base = j.HERE.parent/"featuredates/mac.json.gz"
    mac = json.loads(gzip.decompress(base.read_bytes()))
    sources = {**mac["context"]["sources"],j.wide.MOC:tag("moc")}
    rules = {name:entry["decision"] for name,entry in mac["rows"].items()}
    rules.update({"sharedmemory_unix.cpp":"candidate",j.wide.MOC:"visit-count"})
    misses = sorted(name for name,val in rules.items() if val!="candidate")
    images = {k:tag(k) for k in ("base","trace","base_cc1plus","trace_cc1plus","assembler")}
    ctx = dict(sources=sources,images=images,actions={k:tag("cmd"+k) for k in sources},
               trace_env={k:tag("env"+k) for k in sources},scripts=j.scripts(),kind="object",skipped={})
    seed = dict(format=1,jobs=12,seed_ns=300,control_ns=400,bytes=5000,seal=tag("seal"),
                rules=rules,trace=spans(sources,12),gcc=spans(sources,12),context=ctx,
                products={key:[tag(key),tag("dep"+key)] for key in sources})
    result = dict(format=1,affinity=12,jobs=[2,12],pairs=2,main=j.digest(j.linked.MAIN),
                  scripts=j.scripts(),consumer=tag("main"),seed=seed,cases={})
    for case in p.SCENARIOS:
        ids = deepcopy(seed["products"])
        for name in j.linked.CHANGED:
            ids[name][0] = tag((case if name==j.body_pair.BODY else "header")+name)
        rows = result["cases"][case] = []
        for n,i,order in p.schedule(result["jobs"],result["pairs"]):
            items = {}
            for side in order:
                cache = side=="batch"
                row = dict(setup_lookup_ns=60,compile_restore_ns=100 if cache else 300,
                           archive_ns=20,link_ns=20,total_ns=200 if cache else 400,
                           hits=41 if cache else 0,products=j.digest(j.canonical(ids)),
                           members=j.original.MEMBERS,archive=tag(case+"ar"),app=tag(case+"app"))
                lookup = dict(lookup_ns=50,inspect_ns=30,other_ns=20) if cache else {}
                items[side] = dict(count=7 if case=="body" else 1,ids=deepcopy(ids),row=row,
                                   group=spans(misses if cache else sources,n),lookup=lookup)
            rows.append(dict(jobs=n,index=i,order=order,results=items))
    return result


class Jobs(unittest.TestCase):
    def test_spawned_jobs(self):
        with TemporaryDirectory() as work:
            p.run_child(exercise,work)

    def test_command_and_signature(self):
        plan = small_plan()
        a,b = Path("a.cpp"),Path("b.cpp")
        cmd = plan.command(a,False)
        self.assertEqual(cmd[:-8],plan.base.command(a,False)[:-8])
        self.assertEqual(cmd[-8:],["-MD","-MF","objects/a.d","-MT","objects/a.o","a.cpp","-o","objects/a.o"])
        self.assertFalse(plan.env(a,False))
        self.assertEqual(len(set(plan.env(a,True).values())|set(plan.env(b,True).values())),6)
        key = j.m.slots.action(plan,a)
        self.assertNotEqual(key,j.m.slots.action(plan.base,a))
        self.assertNotEqual(key,j.m.slots.action(plan,b))
        plan.tool.env["LC_ALL"] = "C"
        self.assertNotEqual(key,j.m.slots.action(plan,a))

    def test_reject_foreign_or_ambiguous(self):
        a,b = Path("a.cpp"),Path("b.cpp")
        for raw in (b"objects/b.o: a.cpp\n",b"objects/a.o: b.cpp\n",b"objects/a.o: a.cpp a.gch\n"):
            with self.assertRaises(ValueError):
                j.dep_target(a,raw,restore=False)
        with self.assertRaises(ValueError):
            j.dep_target(b,b"file.o: a.cpp\n",restore=True)
        with self.assertRaises(ValueError):
            j.member(Path("../bad-name.cpp"))
        with TemporaryDirectory() as work,chdir(work),self.assertRaises(ValueError):
            j.build(small_plan(),[a,Path("other/a.cpp")],2)

    def test_boundaries(self):
        self.assertEqual(j.peak([[1,3],[3,6],[4,7],[4,8]]),3)
        self.assertEqual(j.peak([[0,100],[100,200]]),1)
        with self.assertRaises(ValueError):
            j.peak([[1,1]])

    def test_private_edit(self):
        with TemporaryDirectory() as work:
            path = Path(work).resolve()/"demo.cpp"
            path.write_bytes(b"old")
            with self.assertRaises(RuntimeError),p.replaced(path,b"old",b"new"):
                self.assertEqual(path.read_bytes(),b"new")
                raise RuntimeError("test")
            self.assertEqual(path.read_bytes(),b"old")


class Reports(unittest.TestCase):
    def test_schedule_and_roundtrip(self):
        doc = example()
        with TemporaryDirectory() as work:
            path = Path(work)/"result.json"
            p.store(path,doc)
            summary = v.validate(p.load(path))
            with self.assertRaises(FileExistsError):
                p.store(path,doc)
        for scenario in p.SCENARIOS:
            self.assertEqual([r["jobs"] for r in doc["cases"][scenario]],[2,12,12,2])
            for n in (2,12):
                self.assertEqual(summary[scenario][n]["paired_speedup"],2.0)
                self.assertEqual(summary[scenario][n]["batch_peaks"],[min(n,6)]*2)

    def test_phase_aggregation(self):
        doc = example()
        phases = critical.phases(doc["cases"]["header"][0])
        self.assertEqual(phases,dict(setup=60,lookup=50,build=100,
                                    longest_changed=4,longest_other=4,archive_link=40))
        summary = critical.summarize(doc)
        self.assertEqual(set(summary),{"header-j2","header-j12","body-j2","body-j12"})
        doc["cases"]["body"][0]["results"]["batch"]["row"]["total_ns"] = 0
        with self.assertRaises(ValueError):
            critical.summarize(doc)

    def test_reject_tampering(self):
        template = example()
        for field,substitute in (("hits",42),("archive",tag("unexpected")),("app",tag("new")),
                                 ("total_ns",1),("link_ns",0),("members",tag("order"))):
            doc = deepcopy(template)
            doc["cases"]["body"][0]["results"]["batch"]["row"][field] = substitute
            with self.subTest(field=field),self.assertRaises(ValueError):
                v.validate(doc)
        for change in (lambda x:x["group"].update(peak=1),
                       lambda x:x["group"]["intervals"].popitem(),
                       lambda x:x["group"]["intervals"].update({j.body_pair.BODY:[0,50000]}),
                       lambda x:x["ids"].popitem(),lambda x:x.update(count=1),
                       lambda x:x["lookup"].update(other_ns=99)):
            doc = deepcopy(template)
            change(doc["cases"]["body"][0]["results"]["batch"])
            with self.assertRaises(ValueError):
                v.validate(doc)
        for change in (lambda d:d.update(affinity=2),lambda d:d["cases"]["header"].reverse(),
                       lambda d:d["seed"]["context"]["actions"].popitem(),
                       lambda d:d["seed"]["context"]["trace_env"].popitem()):
            doc = deepcopy(template)
            change(doc)
            with self.assertRaises(ValueError):
                v.validate(doc)


if __name__=="__main__":
    unittest.main()
