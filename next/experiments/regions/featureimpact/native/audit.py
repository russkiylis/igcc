#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only replay of a finished, externally frozen native group. Numeric output only."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import chdir
from itertools import combinations
import json
import os
from pathlib import Path
import shlex
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"replay"))
from selective import REGIONS,Native,canonical,digest,h,m,need,read
sys.path[:0] = [str(REGIONS/"featureindex"),str(REGIONS/"featureninja")]
import ninja_graph as g
import precompute as index
import verify_index as verify
import members


def plan_for(base,sources):
    """Reconstruct keys from the existing CMake database. Do not invoke Ninja."""
    plan = object.__new__(g.Plan)
    h.j.Plan.__init__(plan,base)
    plan.outputs = {}
    for row in json.loads(read(g.DB)[0]):
        src = Path(row["file"])
        args = shlex.split(row["command"])
        target = Path(args[-3])
        need(row["directory"]==str(Path.cwd()) and src in sources and src not in plan.outputs
             and g.routes.OBJECT.fullmatch(str(target)) and target.name==src.name+".o"
             and ".." not in target.parts and str(target)==args[-3]
             and Path(row.get("output",target)).absolute()==target.absolute()
             and args==[str(base.tool.ref),*base.flags,"-o",str(target),"-c",str(src)],
             "unexpected CMake command")
        plan.outputs[src] = target
    need(len(set(plan.outputs.values()))==len(sources)==len(plan.outputs),"incomplete plan")
    return plan


def saved_plan(a,report):
    base,sources,ctx = h.j.configure(a)
    need(ctx["kind"]=="object" and not ctx["skipped"] and sources,"incomplete fixture")
    plan = plan_for(base,sources)
    del ctx["actions"]
    commands = {s.name:[plan.command(s,False),plan.command(s,True),plan.env(s,True)] for s in sources}
    identity = digest(canonical([ctx,commands,plan.tool.env,digest(read(a.launcher)[0]),
                                  digest(read(g.PROBE)[0])]))
    need(report["identity"]==identity,"configuration drift")
    return plan,sources


def payloads(store,test,sources,generation):
    """The old lookup runs on the original, untouched header only."""
    slow = h.lookup(store,test,sources,generation,frozen=True)
    expected = {s:payload for s,(reason,payload) in slow.items() if payload is not None}
    need(expected and all(slow[s][0]=="unchanged" for s in expected),"incomplete original")
    fast = Native(store,test,generation,frozen=True)
    need(fast.hits(store,test,sources,frozen=True)==expected,"different live hits")
    slots = {h.action(test,s):s for s in sources}
    need(len(slots)==len(sources) and set(fast.index.payloads)=={h.action(test,s) for s in expected},
         "missing original payload")
    return fast.index,slots,expected


def verify_bundle(store,report,idx,checker=None):
    raw = store.get(report["anchor"])
    bundle = json.loads(raw)
    need(canonical(bundle)==raw and bundle["kind"]==index.KIND and
         bundle["generation"]==report["generation"] and store.get(bundle["selected"])==idx.old
         and store.get(bundle["request"])==index.packed(idx.header,idx.owners)
         and set(bundle["entries"])==set(idx.payloads),"different stored index")
    if checker is not None:
        need(digest(read(checker)[0])==bundle["checker"],"changed checker")
    for i,(cmd,(pin,dep)) in enumerate(idx.payloads.items()):
        product,dependency,keys = bundle["entries"][cmd]
        expected = sorted(k.decode() for k,mask in idx.features.items() if mask&(1<<i))
        need(product==pin and dependency==digest(dep) and
             [k for k in keys if h.NAME.fullmatch(k.encode())]==expected,"different feature index")


def project(store,idx,slots,entries,edit):
    """A hypothetical edit in memory. No substitutions in the live lookup."""
    current = idx.old if edit=="touch" else h.flip(idx.old,edit)
    mode,key = h.classify(idx.old,current)
    need(mode in ("unchanged","feature"),"unsupported edit")
    approved = (1<<len(idx.payloads))-1 if key is None else idx.features.get(key,0)
    collision = 0
    signature = digest(current)
    for path,prior in idx.baseline.items():
        if prior.effective==signature:
            collision |= idx.owners[path]
    approved &= ~collision
    expected = {}
    for i,(cmd,payload) in enumerate(idx.payloads.items()):
        entry = entries[cmd]
        if key is not None:
            logs = {k:store.get(entry["parts"][k]) for k in ("events","features.log")}
            if h.evidence(idx.old,key,tuple(entry["origin"]),logs):
                continue
        if not ((1<<i)&collision):
            expected[slots[cmd]] = payload
    actual = {slots[cmd]:payload for i,(cmd,payload) in enumerate(idx.payloads.items())
              if approved&(1<<i)}
    need(actual==expected,"different projection")
    return approved,actual


def pair_counts(idx,mask,sources):
    """Positive file changes affect every spelling of each physical source."""
    by_file = {}
    for path,stamp in idx.baseline.items():
        if stamp.route.error is None:
            target = os.stat(path)
            physical = target.st_dev,target.st_ino
            by_file[physical] = by_file.get(physical,0)|idx.owners[path]
    physical = [(st.st_dev,st.st_ino) for st in map(os.stat,sources)]
    need(len(set(physical))==len(physical),"source aliases")
    counts = Counter((mask & ~(by_file.get(a,0)|by_file.get(b,0))).bit_count()
                     for a,b in combinations(physical,2))
    return [[n,cases] for n,cases in sorted(counts.items())]


def artifacts(test,sources,expected):
    """Check final cached candidates only. Unrelated GCC outputs may be different."""
    for src in sources:
        obj = test.outputs[src]
        product,dep = read(obj,512<<20)[0],read(g.depfile(obj))[0]
        need(product.startswith(b"\x7fELF") and dep.startswith(bytes(obj)+b": "),"unexpected output")
        if src in expected:
            pin,raw = expected[src]
            need(digest(product)==pin and dep==test.target(src,raw,restore=True),"wrong final output")
    return len(expected)


def archive(test,sources):
    def products():
        for src in sources:
            obj = test.outputs[src]
            raw = read(g.depfile(obj))[0]
            dep = test.target(src,raw,restore=False)
            need(test.header in m.dependencies(dep),"missing selected header")
            yield os.fsencode(obj.name),read(obj,512<<20)[0]
    return members.match(read(g.ARCHIVE,512<<20)[0],products())


def audit(a):
    report = verify.load(Path("group.json"))
    edits = [row["edit"] for row in report["edits"]]
    need((report["format"]==3)==(a.checker is not None),"checker option mismatch")
    options = dict(checker=a.checker) if a.checker is not None else {}
    summary = verify.check(report,edits,len(report["edits"][0]["pairs"]),report["jobs"],**options)
    test,sources = saved_plan(a,report)
    before = g.inventory(test)
    store = h.Store(Path("neutral"))
    original,initial = read(test.header)
    idx,slots,expected = payloads(store,test,sources,report["generation"])
    need(summary["edges"]==len(sources) and len(idx.owners)==summary["paths"],"incomplete coverage")
    verify_bundle(store,report,idx,a.checker)
    entries = store.load()["entries"]
    rows = []
    for case in report["edits"]:
        mask,final = project(store,idx,slots,entries,case["edit"])
        need(len(final)==case["checked"],"changed count")
        if report["format"]==3:
            need(verify.receipt(final)==case["expected"],"different saved decisions")
        rows.append([len(final),pair_counts(idx,mask,sources)])
    confirmed = artifacts(test,sources,final)
    compared = archive(test,sources)
    current,final_stat = read(test.header)
    need(g.inventory(test)==before and original==current and
         m.direct.identity(initial)==m.direct.identity(final_stat) and
         digest(canonical(store.load()))==report["generation"],"unexpected change")
    return [len(sources),len(expected),len(idx.owners),len(set(idx.owners.values())),rows,confirmed,compared]


def main():
    cli = ArgumentParser(description=__doc__)
    for name in ("autogen","launcher"):
        cli.add_argument("--"+name,type=Path,required=True)
    cli.add_argument("--checker",type=Path,help="required for format 3, omit for format 2")
    a = h.j.native.options(cli)
    if a.checker is not None:
        a.checker = a.checker.resolve(strict=True)
    a.autogen = a.autogen.resolve(strict=True)
    a.launcher = a.launcher.resolve(strict=True)
    a.mkspec = None
    need(a.frozen and a.private and not a.sysroot,"native frozen profile required")
    with chdir(a.work):
        print(json.dumps(audit(a),separators=(",",":")))


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        tb = exc.__traceback__
        codes = []
        while tb:
            if Path(tb.tb_frame.f_code.co_filename).name=="audit.py":
                codes.append(tb.tb_lineno)
            tb = tb.tb_next
        print(json.dumps([-1,*codes]))
        sys.exit(2)
