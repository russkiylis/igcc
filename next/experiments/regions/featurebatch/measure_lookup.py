#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay complete datestring lookups in place, without compiling or returning files."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import chdir
import errno
import gzip
import json
import os
from pathlib import Path
from statistics import median
import sys
from time import monotonic_ns as clock
from types import FunctionType, SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
# Import the datestring verifier before its helpers add other experiment paths.
sys.path[:0] = [str(ROOT/"featuredates"), str(ROOT/"batch")]
from verify import validate as validate_dates
from run import configure, pins
import shared
import slots
from slots import AFTER, Slots, canonical, dependencies, digest, direct, native, need, read

MODES = ("ordinary", "shared")
METRICS = ("lookup_ns", "inspect_ns", "other_ns")
SCOPE = "featuredates.Slots.lookup"


def scripts():
    return {**pins(), "measurement":digest(Path(__file__).read_bytes()),
            "shared":digest(Path(shared.__file__).read_bytes()),
            "parent_check":digest((ROOT/"featuredates/verify.py").read_bytes())}


def order(i):
    return list(MODES[::(-1 if i%2 else 1)])


def statistics(samples):
    result = {}
    for key in METRICS:
        normal = [entry["ordinary"][key] for entry in samples]
        pooled = [entry["shared"][key] for entry in samples]
        pairs = list(zip(normal,pooled,strict=True))
        result[key] = dict(ordinary=median(normal),shared=median(pooled),
                           paired_ratio=median(b/a for a,b in pairs),
                           shared_lower=sum(a>b for a,b in pairs))
    return result


def counted_reference(counts):
    """Intercept only the isolated, untimed direct.inspect calls, as in batch/study.py."""
    def record(path):
        counts["stat"] += 1
        try:
            return os.stat(path)
        except OSError as exc:
            if exc.errno in (errno.ENOENT,errno.ENOTDIR):
                counts["negative_stat"] += 1
            raise

    def after(fd):
        st = os.fstat(fd)
        counts.update(fstat=1,read=1,bytes=st.st_size)
        return st

    def tracked(path):
        return SimpleNamespace(stat=lambda:record(path))

    # Path.stat is used for the selected file and each depfile path. Only the
    # cloned checker receives these wrappers. Global os and direct are untouched.
    namespace = dict(vars(direct),os=SimpleNamespace(stat=record,fstat=after),
                     dependencies=lambda raw:[tracked(p) for p in dependencies(raw)])
    counted = FunctionType(direct.inspect.__code__,namespace)
    return lambda names,dep,header:counted(names,dep,tracked(header))


def replay(cache,test,sources,index,mode,*,frozen,counts=None,checks=None):
    """Each group owns its entire inspection state. Return the original payload tuple."""
    need(frozen is True and sources and mode in MODES, "expected a frozen nonempty group")
    pooled = mode=="shared"
    ordinary = counted_reference(counts) if counts is not None and not pooled else direct.inspect
    state, inspections, elapsed = None,0,0

    def inspect(names,dep,header):
        nonlocal state,inspections,elapsed
        need(header==test.header, "mixed headers")
        inspections += 1
        start = clock()
        if pooled:
            if state is None:
                state = shared._Batch(header,counts)
            answer = state.inspect(shared.Request(tuple(names),dep))
        else:
            answer = ordinary(names,dep,header)
        elapsed += clock()-start
        if checks is not None:
            checks.append(answer)
        return answer

    # Same lookup bytecode in both variants. Only the local direct.inspect
    # binding changes, following batch/live.py. No writes to imported modules.
    local = SimpleNamespace(inspect=inspect,queries=direct.queries)
    lookup = FunctionType(Slots.lookup.__code__,dict(vars(slots),direct=local))
    start = clock()
    try:
        results = tuple(lookup(cache,test,s,index) for s in sources)
    finally:
        state = None
    total = clock()-start
    need(inspections==sum(decision=="candidate" for decision,_ in results),
         "late rejection or unexpected inspection count")
    return results,dict(lookup_ns=total,inspect_ns=elapsed,other_ns=total-elapsed)


def clean(data):
    return {n for n,r in data["rows"].items() if all(
        r[k]["status"]==0 and r[k]["diagnostics"]==digest(b"") for k in ("initial","final"))}


def evidence(data):
    return {n:[r["decision"],r["final"]["output"],r["final"]["deps"]]
            if r["decision"]=="candidate" else [r["decision"],None,None]
            for n,r in data["rows"].items()}


def ordinary(cache,test,sources,index,data):
    """Unmodified code path. Validate every decision, depfile and addressed product."""
    results = {}
    actual = {}
    for src in sources:
        choice,payload = cache.lookup(test,src,index)
        results[src.name] = choice,payload
        need((choice=="candidate")==bool(payload), "unexpected payload")
        item = [choice,None,None]
        if payload is not None:
            pin,dep = payload
            output = cache.get(pin)
            need(output and dep, "missing saved bytes")
            item = [choice,digest(output),digest(dep)]
        actual[src.name] = item
    need(actual==evidence(data), "ordinary lookup differs from completed run")
    return results


def benchmark(cache,test,sources,index,expected,rounds,*,frozen):
    need(frozen is True and type(rounds) is int and 2<=rounds<=40 and rounds%2==0,
         "use 2..40 even, balanced rounds on a frozen tree")
    counts = {m:Counter() for m in MODES}
    traces = {}
    for mode in MODES:
        traces[mode] = []
        values,_ = replay(cache,test,sources,index,mode,frozen=frozen,counts=counts[mode],
                          checks=traces[mode])
        need(values==expected, "instrumented decisions or payloads differ")
    need(traces["ordinary"]==traces["shared"] and traces["ordinary"],
         "selected bytes, input fingerprint or physical identity differ")
    samples = []
    for i in range(rounds):
        entry = dict(order=order(i))
        for mode in entry["order"]:
            values,times = replay(cache,test,sources,index,mode,frozen=frozen)
            need(values==expected, "timed decisions or payloads differ")
            entry[mode] = times
        print(i+1,entry["order"],*(entry[m]["lookup_ns"] for m in MODES),flush=True)
        samples.append(entry)
    return dict(counts={k:dict(v) for k,v in counts.items()},samples=samples,
                summary=statistics(samples),inspected=len(traces["ordinary"]))


def study(a):
    need(a.frozen is True,"external freeze required")
    versions = scripts()
    parent = a.work/"report.json.gz"
    raw = read(parent)[0]
    data = json.loads(gzip.decompress(raw))
    validate_dates(data)
    with chdir(a.work):
        test,sources,context = configure(a)
        cache = Slots(Path("slots"))
        previous = cache.load()
        need(context==data["context"]==previous["context"],"wrong tree, toolchain or command")
        need(set(previous["lookup"])==set(context["actions"].values()),"different commands")
        need(previous["rows"].keys()==data["rows"].keys() and all(
             all(data["rows"][n][k]==v for k,v in r.items()) for n,r in previous["rows"].items()),
             "different seed evidence")
        old,st = read(test.header)
        need(digest(old)==AFTER, "expected completed datestring edit")
        index = previous["lookup"]
        all_results = ordinary(cache,test,sources,index,data)
        # Check even the failed input independently. Only the clean cohort
        # enters the times and counters, matching the dated parent report.
        all_shared,_ = replay(cache,test,sources,index,"shared",frozen=a.frozen)
        need(all_shared==tuple(all_results[s.name] for s in sources),"full group disagreement")
        names = clean(data)
        timed = tuple(s for s in sources if s.name in names)
        expected = tuple(all_results[s.name] for s in timed)
        result = benchmark(cache,test,timed,index,expected,a.rounds,frozen=a.frozen)
        need(ordinary(cache,test,sources,index,data)==all_results,"inputs changed during replay")
        now,end = read(test.header)
        need(now==old and direct.identity(st)==direct.identity(end) and cache.load()==previous,
             "generation changed")
        need(configure(a)[2]==context,"changed toolchain, command or sources")
    need(read(parent)[0]==raw and versions==scripts(),"changed report or scripts")
    return dict(schema=1,scope=SCOPE,scripts=versions,parent=digest(raw),kind=context["kind"],
                target=data["target"],attempted=len(sources),timed=len(timed),
                decisions=data["summary"]["decisions"],evidence=digest(canonical(evidence(data))),
                rounds=a.rounds,**result)


if __name__=="__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--mkspec",type=Path)
    p.add_argument("--autogen",type=Path)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--rounds",type=int,default=6)
    a = native.options(p)
    for field in ("mkspec","autogen"):
        if getattr(a,field):
            setattr(a,field,getattr(a,field).resolve(strict=True))
    need(not a.out.exists() and not a.out.is_symlink() and a.out.parent.is_dir()
         and not a.out.resolve().is_relative_to(a.work) and not a.out.resolve().is_relative_to(a.source),
         "need an unused output path outside the dated work tree and sources")
    report = study(a)
    with a.out.open("x") as f:
        json.dump(report,f,indent=2,sort_keys=True)
        f.write("\n")
    print(report["counts"],report["summary"])
