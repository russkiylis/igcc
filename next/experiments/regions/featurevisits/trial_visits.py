#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Test one vs two identical header visits on the private featuremix target."""
from contextlib import chdir, contextmanager, nullcontext
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from time import monotonic_ns as now

from repeated import POLICY, canonical, digest, expand, expected, h, j, narrow, need, read
from run_mix import NAME, audit, check, g, p, ref
import verify_visits as verify


@contextmanager
def edit(header, body, old, name):
    token = name.endswith("-token")
    flag = verify.key(name)
    before = read(body)[0]
    changed = h.flip(old, flag)
    st = body.stat()
    with (p.replaced(body, before, narrow.mutate(before)) if token else nullcontext()):
        with p.replaced(header, old, changed):
            yield changed
    if token:
        os.utime(body, ns=(st.st_atime_ns, st.st_mtime_ns), follow_symlinks=False)


def compare(a, test, sources, seed, original, expanded, name):
    body, = (s for s in sources if s.name == NAME)
    need(body == a.work/"project"/"commands"/NAME and body.resolve() == body, "expected private copy")
    with edit(test.header, body, original, name):
        identity = ref.configure(a)[2]
    orders, pairs = [], []
    with TemporaryDirectory(dir=a.work) as tmp:
        control = None
        for i in range(a.pairs):
            rows = {}
            for side in verify.order(i):
                # All three arms use the same graph, checker, driver and dispatch path.
                with edit(test.header, body, original, name) as changed:
                    arm = "gcc" if side == "gcc" else "mix"
                    anchors = {"mix":expanded if side == "two" else seed["mix"]}
                    print(side, end=" ", flush=True)
                    row, result = narrow.measure(a, arm, identity, changed, Path(tmp), control,
                                                 seed["generation"], anchors)
                    if control is None:
                        control = result
                    need(control == result and result["consumer"] == verify.consumer(name)
                         and audit.archive(test, sources) == len(sources), "invalid result")
                    rows[side] = dict(row, stage=side)
            orders.append(list(rows))
            pairs.append(rows)
        with edit(test.header, body, original, name) as changed:
            cache = h.Store(ref.ROOT)
            one, two = expected(cache, test, sources, seed["generation"], verify.key(name),
                                original, changed)
            entries = cache.load()["entries"]
            modified = {s for s in sources if control["products"][s.name][0] !=
                        entries[h.action(test, s)]["parts"]["product"]}
            need(not set(two) & modified and set(one) <= set(two)
                 and (body in modified) == name.endswith("-token"), "changed object reused")
            refs = {side:dict(receipt=check.old.receipt(data), hits=len(data))
                    for side, data in (("one", one), ("two", two))}
    case = dict(name=name, identity=identity, refs=refs, consumer=control["consumer"],
                changed=len(modified), orders=orders, rows=pairs)
    verify.case(case, a.pairs, seed)
    return case


def run(a):
    pin = verify.code(a.checker, a.group_checker)
    raw = read(Path("mix.json"))[0]
    need(digest(raw) == a.seed, "unknown prior run")
    seed = json.loads(raw)
    check.check(seed, a.checker, a.group_checker, [c["name"] for c in seed["cases"]],
                seed["pairs"], seed["jobs"])
    test, sources, identity = ref.configure(a)
    need(identity == seed["identity"], "wrong configuration")
    original = read(test.header)[0]
    cache = h.Store(ref.ROOT)
    before = now()
    wider, grants = expand(cache, seed["mix"], seed["generation"], frozen=a.frozen)
    elapsed = now()-before
    need(cache.get(json.loads(cache.get(seed["mix"]))["selected"]) == original, "expected seed header")
    print("extension ms", round(elapsed/1e6, 2), "keys", len(grants), "extra", sum(grants.values()),
          flush=True)
    cases = []
    for name in a.edits:
        case = compare(a, test, sources, seed, original, wider, name)
        cases.append(case)
        print(name, verify.stats(case), flush=True)
    need(ref.configure(a)[2] == identity and read(test.header)[0] == original and
         read(Path("mix.json"))[0] == raw and
         digest(canonical(h.Store(ref.ROOT).load())) == seed["generation"], "configuration drift")
    doc = dict(format=1, policy=POLICY, code=pin, seed=a.seed, anchor=wider, jobs=a.jobs, pairs=a.pairs,
               extension_ns=elapsed, keys=len(grants), extra=sum(grants.values()), cases=cases)
    verify.validate(doc, raw, a.seed, a.checker, a.group_checker, a.edits, a.jobs, a.pairs)
    p.store(a.output, doc)
    print("validated", len(cases), flush=True)


def main():
    cli = ref.run_graph.CLI(description=__doc__)
    for field in ("launcher", "checker", "group-checker", "autogen", "output"):
        cli.add_argument("--"+field, type=Path, required=True)
    cli.add_argument("--seed", required=True, help="trusted SHA-256 of the prior mix.json")
    cli.add_argument("--jobs", type=int, required=True)
    cli.add_argument("--pairs", type=int, choices=(1, 2, 4), default=2)
    cli.add_argument("--edits", nargs="+", choices=verify.EDITS, required=True)
    a = j.native.options(cli)
    a.mkspec = None
    for field in ("launcher", "checker", "group_checker", "autogen"):
        setattr(a, field, getattr(a, field).resolve(strict=True))
    need(a.private and a.frozen and not a.sysroot and a.work.is_dir()
         and 1 <= a.jobs <= min(12, len(os.sched_getaffinity(0)))
         and (a.work/"project").resolve(strict=True) == a.work/"project"
         and not a.output.exists() and not a.output.is_symlink()
         and a.output.name.endswith(".json") and a.output.name not in (".", "..")
         and len(a.edits) == len(set(a.edits)), "invalid fixture")
    a.output = a.output.absolute()
    need(a.output.parent == a.work, "keep results in private work directory")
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
            if name in ("repeated", "trial_visits", "verify_visits", "run_mix", "verify_mix",
                        "run_holdout", "mixindex", "groups", "ninja_graph", "selective", "audit",
                        "members", "verify_index", "verify_holdout"):
                steps.append(f"{name}@{tb.tb_lineno}")
            tb = tb.tb_next
        print(" ".join(steps), ref.reason(exc), file=sys.stderr)
        sys.exit(2)
