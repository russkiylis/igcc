#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Mixed .cpp and header edits in an isolated, externally frozen Qt Creator fixture."""
from contextlib import chdir, contextmanager, nullcontext
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

import mixindex as mix
from mixindex import HERE, canonical, digest, fast, h, j, need, read
import verify_mix as check
import run_holdout as ref
from run_holdout import g, p
sys.path.insert(0, str(HERE.parent/"featureimpact/native"))
import audit

NAME = "tokencommand.cpp"
FLAG = "QT_FEATURE_datestring"
PROBE = br'''#include "inputeventcommand.h"
#include "tokencommand.h"
#include <cstdio>
int main() {
    QEvent event(QEvent::Leave);
    QmlDesigner::InputEventCommand input(&event);
    QmlDesigner::TokenCommand command(QString(), 29, {});
    if (input.type() != QEvent::Leave) return 1;
    std::printf("event %d token %d\n", input.count(), int(command.tokenNumber()));
}
'''


def mutate(raw):
    old = b"    return m_tokenNumber;"
    new = b"    return m_tokenNumber == 29 ? 36 : m_tokenNumber;"
    need(raw.count(old) == 1 and new not in raw, "unexpected token command implementation")
    return raw.replace(old, new)


@contextmanager
def edit(header, body, old, name):
    # Repeated trials must have the same baseline for the timestamp-aware helper.
    # The selected header's fresh timestamp forces a real 47-edge Ninja rebuild.
    before = read(body)[0]
    stamp = body.stat()
    after = before if name == "flag" else mutate(before)
    changed = old if name == "touch-body" else h.flip(old, FLAG)
    with (nullcontext() if before == after else p.replaced(body, before, after)):
        with p.replaced(header, old, changed):
            yield changed
    if before != after:
        os.utime(body, ns=(stamp.st_atime_ns, stamp.st_mtime_ns), follow_symlinks=False)


def selected(decisions):
    return {s:pair for s, (_, pair) in decisions.items() if pair is not None}


def measure(a, name, identity, expected, folder, control, generation, anchors):
    if name == "gcc":
        return ref.measure(a, name, identity, expected, folder, control)
    before = read(g.NINJA_LOG)[0]
    start = now()
    test, sources, actual = ref.configure(a)
    need(actual == identity, "configuration drift")
    p.private_file(test.header, digest(expected))
    stamps = ref.dependency_state(test)
    begin = now()
    store = h.Store(ref.ROOT)
    choose, checker = (mix.choose, a.group_checker) if name == "mix" else (fast.choose, a.checker)
    decisions, live = choose(store, test, sources, generation, anchors[name], checker, frozen=a.frozen)
    lookup = now() - begin
    hits = selected(decisions)
    controller = ref.Requests(test, live, decisions) if hits else None
    with (ref.dispatch.endpoint(controller) if controller else nullcontext(test.tool.env)) as env:
        ready = now()
        ref.invoke(env, a.jobs)
        end = now()
    ref.dependency_state(test, stamps)
    g.check_noop(test, a.jobs, g.check_edges(test, before))
    need(ref.configure(a)[2] == identity, "command drift")
    p.private_file(test.header, digest(expected))
    result = ref.outputs(test, sources, folder, control is None)
    need(control is None or control == result, "output or graph differs")
    row = dict(stage=name, edges=len(sources), total_ns=end-start, setup_ns=ready-start,
               lookup_ns=lookup, ninja_ns=end-ready, compiled=len(sources)-len(hits), hits=len(hits),
               noop=True, outputs=digest(canonical(result)), link_deps=result["link_deps"],
               memory_bytes=live.size, attempted=True, receipt=check.old.receipt(hits))
    print(name, round(row["total_ns"]/1e9, 4), "s", len(hits), "hits", flush=True)
    return row, result


def compare(a, test, sources, name, old, baseline, generation, anchors):
    body, = (s for s in sources if s.name == NAME)
    need(body == a.source/"commands"/NAME and body.resolve() == body, "not a private command")
    orders, pairs = [], []
    with edit(test.header, body, old, name):
        identity = ref.configure(a)[2]
    with TemporaryDirectory(dir=a.work) as tmp:
        control = None
        for i in range(a.pairs):
            rows = {}
            for side in check.order(i):
                with edit(test.header, body, old, name) as changed:
                    row, result = measure(a, side, identity, changed, Path(tmp), control,
                                          generation, anchors)
                    if control is None:
                        control = result
                    need(result == control and result["consumer"] == check.output(name)
                         and audit.archive(test, sources) == len(sources), "invalid linked program")
                    rows[side] = row
            orders.append(list(rows))
            pairs.append(rows)
        # Recompute actual reuse with the independent per-command validator off the clock.
        with edit(test.header, body, old, name):
            store = h.Store(ref.ROOT)
            slow = selected(h.lookup(store, test, sources, generation, frozen=a.frozen))
            need(name == "flag" or body not in slow, "stale source restored")
            expected = check.old.receipt(slow)
            need(all(rows["mix"]["receipt"] == expected and rows["mix"]["hits"] == len(slow)
                     for rows in pairs), "incorrect hit set")
        changed_count = sum(control["products"][s.name][0] != baseline["products"][s.name][0]
                            for s in sources)
        need(name == "flag" or control["products"][NAME][0] != baseline["products"][NAME][0],
             "edited object did not change")
    return dict(name=name, identity=identity, expected=expected, hits=len(slow), orders=orders,
                rows=pairs, consumer=control["consumer"], changed=changed_count)


def study(a):
    code = check.code(a.checker, a.group_checker)
    base, sources, ctx = j.configure(a)
    p.sources_checked(ctx)
    original = read(base.header)[0]
    probe = Path.cwd()/"probe.cpp"
    with probe.open("xb") as f:
        f.write(PROBE)
    j.linked.command(base.tool.env, [base.tool.ref, *base.flags, "-c", probe, "-o", g.PROBE])
    g.configure(base, sources, a.launcher, a.work/"fixture")
    test, sources, identity = ref.configure(a)
    with TemporaryDirectory(dir=a.work) as tmp:
        store = h.Store(ref.ROOT, create=True)
        seed, initial = ref.measure(a, "seed", identity, original, Path(tmp), store=store)
        with p.replaced(test.header, original, original):
            control, ordinary = ref.measure(a, "control", identity, original, Path(tmp), initial)
            need(ordinary["consumer"] == check.output("flag")
                 and audit.archive(test, sources) == len(sources), "invalid original program")
    t = now()
    generation = store.seal(test, sources, ordinary["products"])
    sealed = now()
    index, paths = fast.build(store, test, sources, generation, a.checker, frozen=a.frozen)
    indexed = now()
    grouped, count, masks = mix.build(store, test, sources, generation, a.group_checker, frozen=a.frozen)
    built = now()
    need(paths == count, "different path coverage")
    print("paths", paths, "groups", masks, "seal/index/mix ms",
          [round((b-a)/1e6) for a, b in ((t, sealed), (sealed, indexed), (indexed, built))],
          flush=True)
    del store
    anchors = dict(index=index, mix=grouped)
    cases = []
    for name in a.edits:
        case = compare(a, test, sources, name, original, ordinary, generation, anchors)
        print(name, check.stats(case), flush=True)
        cases.append(case)
    need(read(test.header)[0] == original and ref.configure(a)[2] == identity
         and digest(canonical(h.Store(ref.ROOT).load())) == generation, "final state drift")
    return dict(format=1, code=code, identity=identity, generation=generation, **anchors,
                paths=paths, groups=masks, jobs=a.jobs, pairs=a.pairs, seed=seed, control=control,
                seal_ns=sealed-t, index_ns=indexed-sealed, mix_ns=built-indexed, cases=cases)


def main():
    cli = ref.run_graph.CLI(description=__doc__)
    for name in ("autogen", "launcher", "checker", "group-checker"):
        cli.add_argument("--"+name, type=Path, required=True)
    cli.add_argument("--jobs", type=int, default=2)
    cli.add_argument("--pairs", type=int, choices=(1, 2, 4), default=2)
    cli.add_argument("--edits", nargs="+", choices=check.EDITS, default=["mixed"])
    a = j.native.options(cli)
    for name in ("launcher", "checker", "group_checker", "autogen"):
        setattr(a, name, getattr(a, name).resolve(strict=True))
    a.mkspec = None
    need(a.private and not a.sysroot and a.frozen and len(set(a.edits)) == len(a.edits)
         and all(os.access(f, os.X_OK) for f in (a.launcher, a.checker, a.group_checker))
         and 1 <= a.jobs <= min(12, len(os.sched_getaffinity(0))), "bad setup")
    g.safe(a.work)
    j.native.prepare(a)
    # Never modify the checkout (or a symlink into it).
    need(not any(f.is_symlink() for f in a.source.rglob("*")), "expected a plain project copy")
    a.source = shutil.copytree(a.source, a.work/"project", symlinks=True)
    with chdir(a.work):
        data = study(a)
        check.check(data, a.checker, a.group_checker, a.edits, a.pairs, a.jobs)
        p.store(Path("mix.json"), data)
        print("validated", len(data["cases"]), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        tb, codes = exc.__traceback__, []
        while tb:
            name = Path(tb.tb_frame.f_code.co_filename).stem
            if name in ("run_mix", "verify_mix", "mixindex", "run_holdout", "audit", "members",
                        "precompute", "selective", "groups", "ninja_graph", "verify_index", "verify_holdout", "native", "trial", "slots", "wide", "run"):
                codes.append(f"{name}@{tb.tb_lineno}")
            tb = tb.tb_next
        print(" ".join(codes), ref.reason(exc), file=sys.stderr)
        sys.exit(2)
