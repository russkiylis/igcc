#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare a native group index and the original per-command checks on real Ninja edges."""
from contextlib import chdir, nullcontext
from pathlib import Path
import os
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

import precompute as fast
from precompute import canonical, digest, h, j, need, read
import run_holdout as ref
from run_holdout import g, p
import verify_index as audit

SIDES = ("gcc", "batch", "index")


def measured(a, identity, expected, folder, control, generation, anchor, plan):
    before = read(g.NINJA_LOG)[0]
    start = now()
    cache = h.Store(ref.ROOT)
    test, sources = plan
    attempt = fast.possible(cache, test.header, anchor)
    preflight = now() - start
    if attempt:
        test, sources, current = ref.configure(a)
        need(identity == current, "configuration changed")
    p.private_file(test.header, digest(expected))
    stamps = ref.dependency_state(test)
    t = now()
    decisions, live = (fast.choose(cache, test, sources, generation, anchor,
                                   a.checker, frozen=a.frozen) if attempt else ({}, fast.Products()))
    lookup = preflight + now() - t
    hits = sum(pair[1] is not None for pair in decisions.values())
    controller = ref.Requests(test, live, decisions) if hits else None
    with (ref.dispatch.endpoint(controller) if controller else nullcontext(test.tool.env)) as env:
        ready = now()
        ref.invoke(env, a.jobs)
        end = now()
    ref.dependency_state(test, stamps)
    g.check_noop(test, a.jobs, g.check_edges(test, before))
    need(ref.configure(a)[2] == identity, "configuration drift")
    p.private_file(test.header, digest(expected))
    result = ref.outputs(test, sources, folder, control is None)
    need(control is None or control == result, "incorrect graph or outputs")
    row = dict(stage="index", attempted=attempt, total_ns=end-start, setup_ns=ready-start, ninja_ns=end-ready,
               lookup_ns=lookup, edges=len(sources), hits=hits, compiled=len(sources)-hits,
               noop=True, outputs=digest(canonical(result)), link_deps=result["link_deps"],
               memory_bytes=live.size)
    restored = {src: pair for src, (_, pair) in decisions.items() if pair is not None}
    return row, result, audit.receipt(restored)


def compare(a, identity, header, old, edit, generation, anchor, baseline, plan):
    changed = old if edit == "touch" else h.flip(old, edit)
    pairs, orders, restored = [], [], []
    with TemporaryDirectory(dir=a.work) as tmp:
        control = None
        for i in range(a.pairs):
            rows = {}
            # Always compare original and indexed validation in opposite orders.
            for side in audit.order(i):
                with p.replaced(header, old, changed):
                    if side == "index":
                        row, result, pin = measured(a, identity, changed, Path(tmp), control,
                                                    generation, anchor, plan)
                        restored.append(pin)
                    else:
                        row, result = ref.measure(a, side, identity, changed, Path(tmp), control,
                                                  seal=generation)
                rows[side] = row
                if control is None:
                    control = result
                need(result == control and row["noop"] is True, "non-repeatable product")
            need(rows["index"]["hits"] == rows["batch"]["hits"], "changed cache coverage")
            orders.append(list(rows))
            pairs.append(rows)
        # Check the identities of all hits and their exact payloads off the clock.
        test, sources = plan
        with p.replaced(header, old, changed):
            cache = h.Store(ref.ROOT)
            slow = h.lookup(cache, test, sources, generation, frozen=a.frozen)
            quick = (fast.choose(cache, test, sources, generation, anchor, a.checker,
                                 frozen=a.frozen)[0] if fast.possible(cache, header, anchor) else {})
            reference = {src: pair for src, (_, pair) in slow.items() if pair is not None}
            actual = {src: pair for src, (_, pair) in quick.items() if pair is not None}
            need(actual == reference and len(actual) == rows["index"]["hits"], "changed decisions")
    need(restored == [audit.receipt(reference)] * a.pairs, "time-trial hit set changed")
    return dict(edit=edit, changed=baseline!=control, pairs=pairs, checked=len(actual),
                orders=orders, restored=restored, expected=audit.receipt(reference))


def metrics(case):
    def med(side, key):
        return median(pair[side][key] for pair in case["pairs"])
    hits = {pair[side]["hits"] for pair in case["pairs"] for side in ("batch", "index")}
    need(len(hits) == 1, "unstable coverage")
    return dict(changed=case["changed"], hits=hits.pop(),
                total_ms=[round(med(side,"total_ns")/1e6, 3) for side in SIDES],
                lookup_ms=[round(med(side,"lookup_ns")/1e6, 3) for side in SIDES[1:]],
                speedup=round(median(row["gcc"]["total_ns"]/row["index"]["total_ns"]
                                     for row in case["pairs"]), 5))


def run(a):
    code, ref_code = audit.source(a.checker), ref.measurement()
    base, sources, ctx = j.configure(a)
    p.sources_checked(ctx)
    original = read(base.header)[0]
    probe = Path.cwd()/"probe.cpp"
    probe.write_bytes(j.linked.MAIN)
    j.linked.command(base.tool.env,[base.tool.ref,*base.flags,"-c",probe,"-o",g.PROBE])
    g.configure(base,sources,a.launcher,a.work/"fixture")
    test,sources,identity = ref.configure(a)
    with TemporaryDirectory(dir=a.work) as tmp:
        store = h.Store(ref.ROOT,create=True)
        seed, initial = ref.measure(a,"seed",identity,original,Path(tmp),store=store)
        with p.replaced(test.header,original,original):
            fresh, ordinary = ref.measure(a,"control",identity,original,Path(tmp),initial)
    t = now()
    generation = store.seal(test, sources, ordinary["products"])
    sealed = now()
    anchor, n = fast.build(store,test,sources,generation,a.checker,frozen=a.frozen)
    built = now()
    print("paths", n, "seal ms", round((sealed-t)/1e6), "index ms", round((built-sealed)/1e6),
          flush=True)
    del store
    edits = []
    for i, edit in enumerate(a.edits):
        answer = compare(a, identity, test.header, original, edit, generation, anchor, ordinary,
                         (test, sources))
        print("case", i+1, metrics(answer), flush=True)
        edits.append(answer)
    need(read(test.header)[0] == original and ref.configure(a)[2] == identity,
         "source or configuration drift")
    need(code == audit.source(a.checker) and ref_code == ref.measurement() and
         digest(canonical(h.Store(ref.ROOT).load())) == generation, "changed measurement")
    return dict(format=3,reference=ref_code,source=code,identity=identity,generation=generation,
                anchor=anchor, paths=n,jobs=a.jobs,seed=seed,control=fresh,
                seal_ns=sealed-t,index_ns=built-sealed,edits=edits)


def main():
    cli = ref.run_graph.CLI(description=__doc__)
    for name in ("autogen","launcher","checker"):
        cli.add_argument("--"+name, type=Path, required=True)
    cli.add_argument("--jobs",type=int,default=12)
    cli.add_argument("--pairs",type=int,choices=(1,2,4),default=2)
    cli.add_argument("--edits",nargs="+",default=["touch","QT_FEATURE_datestring"])
    a = j.native.options(cli)
    for key in ("launcher","checker","autogen"):
        setattr(a,key,getattr(a,key).resolve(strict=True))
    a.mkspec = None
    need(a.private and not a.sysroot and a.frozen and os.access(a.launcher,os.X_OK)
         and os.access(a.checker,os.X_OK) and len(set(a.edits))==len(a.edits)
         and 1<=a.jobs<=min(12,len(os.sched_getaffinity(0))),"bad setup")
    os.umask(0o077)
    g.safe(a.work)
    j.native.prepare(a)
    with chdir(a.work):
        data = run(a)
        audit.check(data, a.edits, a.pairs, a.jobs, a.checker)
        p.store(Path("group.json"), data)


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        tb = exc.__traceback__
        codes = []
        while tb:
            name = Path(tb.tb_frame.f_code.co_filename).stem
            if name in ("precompute","study","run_holdout"):
                codes.append(f"{name}@{tb.tb_lineno}")
            tb = tb.tb_next
        print(" ".join(codes), ref.run_graph.failure(exc), file=sys.stderr)
        sys.exit(2)
