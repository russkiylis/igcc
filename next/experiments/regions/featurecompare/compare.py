#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare ordinary GCC, local ccache and the selective experiment on the very same Ninja graph."""
from contextlib import chdir
from functools import partial
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

import ccache_arm as cc
from ccache_arm import canonical, digest, g, need, read, ref
from pipeline import Enrolled, NAME, audit, check, edit, expand, expected, h, j, p, timed, visits
import verify_compare as verify


def cached(a, state, identity, changed, folder, control, env):
    test, sources = state.test, state.sources
    need(ref.configure(a)[2] == identity, "unexpected invocation")
    p.private_file(test.header, digest(changed))
    stamps = ref.dependency_state(test)
    log = read(g.NINJA_LOG)[0]
    before = cc.stats(env)
    start = now()
    ref.invoke(env, a.jobs)
    elapsed = now()-start
    counters = cc.delta(before, cc.stats(env), len(sources))
    ref.dependency_state(test, stamps)
    g.check_noop(test, a.jobs, g.check_edges(test, log))
    need(ref.configure(a)[2] == identity, "configuration drift")
    p.private_file(test.header, digest(changed))
    result = ref.outputs(test, sources, folder, control is None)
    need(control is None or result == control, "different ccache outcome")
    hits = sum(counters[:2])
    row = dict(stage="ccache", edges=len(sources), total_ns=elapsed, setup_ns=0,
               ninja_ns=elapsed, counters=counters, hits=hits, compiled=counters[2],
               noop=True, outputs=digest(canonical(result)), link_deps=result["link_deps"])
    print("ccache", round(elapsed/1e9, 4), "s", counters, flush=True)
    return row, result


def seed_cache(a, state, seed, original, directory):
    directory.mkdir(mode=0o700)
    with (directory/"ccache.conf").open("xb"):
        pass
    env = cc.environment(state.test, directory)
    settings = cc.settings(env)
    need(cc.stats(env) == [0, 0, 0], "not an empty cache")
    with TemporaryDirectory(dir=a.work) as tmp:
        with p.replaced(state.test.header, original, original):
            row, control = cached(a, state, seed["identity"], original, Path(tmp), None, env)
            need(row["compiled"] == len(state.sources) and row["outputs"] == seed["control"]["outputs"]
                 and audit.archive(state.test, state.sources) == len(state.sources), "invalid ccache fill")
        pin = cc.snapshot(directory)
        # Prove a clone is usable on the original inputs. This warmed clone is discarded.
        with TemporaryDirectory(dir=a.work) as clone, p.replaced(state.test.header, original, original):
            duplicate = cc.clone(directory, pin, Path(clone)/"cache", state.test, settings)
            warm, _ = cached(a, state, seed["identity"], original, Path(tmp), control, duplicate)
            need(warm["hits"] == len(state.sources), "incomplete warm control")
    return settings, pin, row, warm


def compare(a, state, seed, expanded, name, cache_dir, settings, pin):
    test, sources = state.test, state.sources
    old = read(test.header)[0]
    body, = (s for s in sources if s.name == NAME)
    need(body == a.work/"project"/"commands"/NAME and body.resolve() == body, "bad private source")
    generation = seed["generation"]
    with edit(test.header, body, old, name):
        identity = ref.configure(a)[2]
    orders, pairs = [], []
    with TemporaryDirectory(dir=a.work) as tmp:
        control = None
        for i in range(a.pairs):
            rows = {}
            for side in verify.order(i, a.layered):
                with TemporaryDirectory(dir=a.work) as directory:
                    if side in ("ccache", "layered"):
                        # Copy from the original fill every time. There is no cached
                        # answer for this edit from a previous arm, case or round.
                        env = cc.clone(cache_dir, pin, Path(directory)/"cache", test, settings)
                    with edit(test.header, body, old, name) as changed:
                        if side == "gcc":
                            row, result = ref.measure(a, "gcc", identity, changed, Path(tmp), control)
                        elif side == "ccache":
                            row, result = cached(a, state, identity, changed, Path(tmp), control, env)
                        else:
                            layered = side == "layered"
                            if layered:
                                before = cc.stats(env)
                            serve = partial(cc.Fallback, env=env) if layered else ref.Requests
                            row, result = timed(a, state, expanded, generation, identity,
                                                changed, Path(tmp), control, requests=serve)
                            if layered:
                                counts = cc.delta(before, cc.stats(env), row["compiled"])
                                row.update(stage=side, counters=counts)
                                print("layered ccache", counts, flush=True)
                        if control is None:
                            control = result
                        need(result == control and result["consumer"] == visits.consumer(name)
                             and audit.archive(test, sources) == len(sources), "bad program or archive")
                        rows[side] = row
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
    verify.case(case, a.pairs, seed, a.layered)
    return case


def run(a):
    raw = read(Path("mix.json"))[0]
    need(a.seed == digest(raw), "wrong parent")
    seed = json.loads(raw)
    code = verify.code(a)
    check.check(seed, a.checker, a.group_checker, [r["name"] for r in seed["cases"]],
                seed["pairs"], seed["jobs"])
    before = now()
    cache = h.Store(ref.ROOT)
    expanded, _ = expand(cache, seed["mix"], seed["generation"], frozen=a.frozen)
    state = Enrolled(a, seed["identity"])
    enroll = now()-before
    original = read(state.test.header)[0]
    need(cache.get(json.loads(cache.get(seed["mix"]))["selected"]) == original, "wrong seed input")
    with TemporaryDirectory(dir=a.work) as directory:
        cache_dir = Path(directory)/"original"
        settings, pin, cold, warm = seed_cache(a, state, seed, original, cache_dir)
        cases = []
        for name in a.edits:
            case = compare(a, state, seed, expanded, name, cache_dir, settings, pin)
            cases.append(case)
            print(name, verify.stats(case, a.layered), flush=True)
        need(cc.snapshot(cache_dir) == pin, "ccache generation drift")
    need(ref.configure(a)[2] == seed["identity"] and read(Path("mix.json"))[0] == raw
         and digest(canonical(cache.load())) == seed["generation"], "configuration changed")
    data = dict(format=1, code=code, seed=a.seed, anchor=expanded, enroll_ns=enroll,
                version=settings[0], settings=settings[1], cache=pin, cold=cold, warm=warm,
                jobs=a.jobs, pairs=a.pairs, layered=a.layered, cases=cases)
    verify.validate(data, raw, a)
    p.store(a.output, data)
    print("validated", len(cases), flush=True)


def main():
    cli = ref.run_graph.CLI(description=__doc__)
    for name in ("launcher", "checker", "group-checker", "images", "autogen", "output"):
        cli.add_argument("--"+name, type=Path, required=True)
    cli.add_argument("--seed", required=True)
    cli.add_argument("--jobs", type=int, required=True)
    cli.add_argument("--pairs", type=int, choices=(1, 2, 6), default=2)
    cli.add_argument("--layered", action="store_true", help="also run ccache on selective misses")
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
            if name in ("compare", "ccache_arm", "verify_compare", "pipeline", "check_tools",
                        "verify_pipeline", "verify_visits", "run_holdout", "ninja_graph"):
                steps.append(f"{name}@{tb.tb_lineno}")
            tb = tb.tb_next
        print(" ".join(steps), ref.reason(exc), file=sys.stderr)
        sys.exit(2)
