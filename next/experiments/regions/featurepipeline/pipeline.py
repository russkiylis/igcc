#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Overlap image, command, dependency and payload checks. Never launch on an incomplete proof."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import chdir, nullcontext
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from time import monotonic_ns as now

from check_tools import Enrolled, canonical, digest, g, h, j, narrow, need, p, read, ref
from repeated import expand, expected, mix
from run_mix import NAME, audit, check
from trial_visits import edit
import verify_visits as visits
import verify_pipeline as verify


def gate(a, state, anchor, generation, identity, header):
    """The tasks have immutable inputs. No task can publish or modify an output."""
    def query():
        t = now()
        choices, payload = mix.choose(h.Store(ref.ROOT), state.test, state.sources, generation,
                                      anchor, a.group_checker, frozen=a.frozen)
        return choices, payload, now()-t

    def images():
        t = now()
        state.check_images(a)
        return now()-t

    start = now()
    # At -j2 use one helper lane for images, the other for the plan then lookup.
    with ThreadPoolExecutor(max_workers=2 if a.jobs >= 4 else 1) as pool:
        checked = pool.submit(images)
        pending = pool.submit(query) if a.jobs >= 4 else None
        plan_begin = now()
        test, sources = state.check_plan(a, identity)
        p.private_file(test.header, digest(header))
        stamps = ref.dependency_state(test)
        plan_ns = now()-plan_begin
        decisions, live, lookup_ns = pending.result() if pending is not None else query()
        image_ns = checked.result()
    need(set(decisions) == set(sources) and sources == state.sources, "changed membership")
    p.private_file(test.header, digest(header))
    return (test, sources, decisions, live, stamps,
            dict(plan_ns=plan_ns, image_ns=image_ns, lookup_ns=lookup_ns, gate_ns=now()-start))


def timed(a, state, anchor, generation, identity, changed, folder, reference, *, requests=ref.Requests):
    before = read(g.NINJA_LOG)[0]
    start = now()
    test, sources, decisions, live, stamps, timers = gate(a, state, anchor, generation, identity, changed)
    hits = narrow.selected(decisions)
    controller = requests(test, live, decisions) if hits else None
    with (ref.dispatch.endpoint(controller) if controller else nullcontext(test.tool.env)) as env:
        ready = now()
        ref.invoke(env, a.jobs)
        end = now()
    ref.dependency_state(test, stamps)
    g.check_noop(test, a.jobs, g.check_edges(test, before))
    need(ref.configure(a)[2] == identity, "different configuration")
    p.private_file(test.header, digest(changed))
    result = ref.outputs(test, sources, folder, reference is None)
    need(reference is None or result == reference, "different output")
    row = dict(stage="overlap", edges=len(sources), total_ns=end-start, setup_ns=ready-start,
               ninja_ns=end-ready, compiled=len(sources)-len(hits), hits=len(hits),
               noop=True, outputs=digest(canonical(result)), link_deps=result["link_deps"],
               memory_bytes=live.size, attempted=True, receipt=check.old.receipt(hits), **timers)
    print("overlap", round(row["total_ns"]/1e9, 4), "s", len(hits), "hits",
          "gate ms", round(timers["gate_ns"]/1e6, 2), flush=True)
    return row, result


def compare(a, state, seed, expanded, name):
    test, sources = state.test, state.sources
    old = read(test.header)[0]
    body, = (src for src in sources if src.name == NAME)
    need(body == a.work/"project"/"commands"/NAME and body.resolve() == body, "expected private copy")
    generation = seed["generation"]
    with edit(test.header, body, old, name):
        identity = ref.configure(a)[2]
    orders, pairs = [], []
    with TemporaryDirectory(dir=a.work) as tmp:
        control = None
        for i in range(a.pairs):
            rows = {}
            for side in verify.order(i):
                with edit(test.header, body, old, name) as changed:
                    if side == "overlap":
                        row, result = timed(a, state, expanded, generation, identity,
                                            changed, Path(tmp), control)
                    else:
                        stage = "mix" if side == "serial" else "gcc"
                        row, result = narrow.measure(a, stage, identity, changed, Path(tmp), control,
                                                     generation, {"mix":expanded})
                    if control is None:
                        control = result
                    need(result == control and result["consumer"] == visits.consumer(name)
                         and audit.archive(test, sources) == len(sources), "bad consumer or archive")
                    rows[side] = dict(row, stage=side)
            orders.append(list(rows))
            pairs.append(rows)
        with edit(test.header, body, old, name) as changed:
            cache = h.Store(ref.ROOT)
            _, hits = expected(cache, test, sources, generation, visits.key(name), old, changed)
            entries = cache.load()["entries"]
            modified = {s for s in sources if control["products"][s.name][0] !=
                        entries[h.action(test, s)]["parts"]["product"]}
            need(not set(hits) & modified and (body in modified) == name.endswith("-token"),
                 "unexpected hit")
    case = dict(name=name, identity=identity, consumer=control["consumer"], changed=len(modified),
                hits=len(hits), receipt=check.old.receipt(hits), orders=orders, rows=pairs)
    verify.case(case, a.pairs, seed)
    return case


def run(a):
    raw = read(Path("mix.json"))[0]
    need(a.seed == digest(raw), "wrong parent")
    seed = json.loads(raw)
    code = verify.code(a.checker, a.group_checker, a.images)
    check.check(seed, a.checker, a.group_checker, [r["name"] for r in seed["cases"]],
                seed["pairs"], seed["jobs"])
    start = now()
    cache = h.Store(ref.ROOT)
    anchor, _ = expand(cache, seed["mix"], seed["generation"], frozen=a.frozen)
    state = Enrolled(a, seed["identity"])
    setup = now()-start
    need(cache.get(json.loads(cache.get(seed["mix"]))["selected"]) == read(state.test.header)[0],
         "wrong seed input")
    print("enroll ms", round(setup/1e6, 2), flush=True)
    cases = []
    for name in a.edits:
        case = compare(a, state, seed, anchor, name)
        cases.append(case)
        print(name, verify.stats(case), flush=True)
    need(ref.configure(a)[2] == seed["identity"] and read(Path("mix.json"))[0] == raw
         and digest(canonical(cache.load())) == seed["generation"], "final state drift")
    report = dict(format=1, seed=a.seed, code=code, enroll_ns=setup,
                  jobs=a.jobs, pairs=a.pairs, anchor=anchor, cases=cases)
    verify.validate(report, raw, a)
    p.store(a.output, report)
    print("validated", len(cases), flush=True)


def main():
    cli = ref.run_graph.CLI(description=__doc__)
    for name in ("launcher", "checker", "group-checker", "images", "autogen", "output"):
        cli.add_argument("--"+name, type=Path, required=True)
    cli.add_argument("--seed", required=True)
    cli.add_argument("--jobs", type=int, required=True)
    cli.add_argument("--pairs", type=int, choices=(1, 2, 4), default=2)
    cli.add_argument("--edits", nargs="+", choices=visits.EDITS, required=True)
    a = j.native.options(cli)
    a.mkspec = None
    for name in ("launcher", "checker", "group_checker", "autogen", "images"):
        setattr(a, name, getattr(a, name).resolve(strict=True))
    a.output = a.output.absolute()
    need(a.private and not a.sysroot and a.frozen and a.work.is_dir()
         and 2 <= a.jobs <= min(12, len(os.sched_getaffinity(0)))
         and (a.work/"project").resolve(strict=True) == a.work/"project"
         and a.output.parent == a.work and a.output.suffix == ".json"
         and not a.output.exists() and not a.output.is_symlink()
         and len(a.edits) == len(set(a.edits)), "invalid setup")
    a.source = a.work/"project"
    os.umask(0o077)
    with chdir(a.work):
        run(a)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        tb, steps = exc.__traceback__, []
        while tb:
            name = Path(tb.tb_frame.f_code.co_filename).stem
            if name in ("pipeline", "check_tools", "verify_pipeline", "verify_visits", "trial_visits",
                        "mixindex", "repeated", "run_holdout", "ninja_graph", "run_mix", "verify_mix"):
                steps.append(f"{name}@{tb.tb_lineno}")
            tb = tb.tb_next
        print(" ".join(steps), ref.reason(exc), file=sys.stderr)
        sys.exit(2)
