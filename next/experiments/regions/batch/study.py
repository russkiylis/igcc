#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare dependency validation only, on a frozen private trial.py --direct tree."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import chdir
import errno
import json
import os
from pathlib import Path
import sys
from time import monotonic_ns
from types import FunctionType, SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT)]
try:
    import direct
    import verify_regions
    from shared import Request, inspect_all
    from store import dependencies, digest, identity, mask, need, private, read
    from verify_batch import MODES, order, scripts, summary, verify
finally:
    del sys.path[:2]

HEADER = Path("../src/local_setting.h")


def select(report):
    """Bind four actual manifests to the *final* products of the Qt trial."""
    verify_regions.validate(report)
    need(report["direct"], "need direct trial evidence")
    folder = Path(".igcc-regions")
    private(folder)
    saved = [report["edits"][-1], *report["rows"][-1][1:]]
    expected = {step["output"]: (i, step["deps"]) for i, step in enumerate(saved)}
    current = read(HEADER)[0]
    need(current.count(b" = 311;") == 1, "expected final 311 setting")
    hypothetical = current.replace(b" = 311;", b" = 619;")
    chosen, recorded, compatible = {}, set(), set()
    relocated = 0
    for entry in folder.iterdir():
        if not entry.is_dir():
            continue
        private(entry)
        meta = read(entry/"meta")[0]
        m = json.loads(meta)
        need(digest(meta) == entry.name and m["version"] == 1 and direct.HEX.fullmatch(m["action"]),
             "invalid entry")
        data, dep, search = (read(entry/n)[0] for n in ("selected", "dep", "search"))
        need(digest(data) == m["raw"] and digest(dep) == m["deps"] and digest(search) == m["search"]
             and digest(read(entry/"output", 512 << 20)[0]) == m["output"], "changed archive")
        need(m["output"] not in recorded, "duplicate product")
        recorded.add(m["output"])
        if m["output"] not in expected:
            continue
        i, dep_hash = expected[m["output"]]
        need(dep_hash == m["deps"] and data == current and
             dependencies(dep)[0] == Path("../src") / verify_regions.FILES[i], "wrong command inputs")
        request = Request(tuple(direct.queries(search)), dep)
        actual, observed, _ = direct.inspect(request.names, dep, HEADER)
        need(actual == data and observed == m["inputs"], "snapshot no longer matches")
        need(m["slots"] and mask(current, m["slots"]) == m["normalized"], "unverified ranges")
        if mask(hypothetical, m["slots"]) == m["normalized"]:
            compatible.add(i)
        # Never relax the selected-path check, even though this benchmark
        # does not need to return a cached product to any command.
        hit = direct.get(folder, m["action"], HEADER)
        if m["selected"] != digest(os.fsencode(HEADER.resolve(strict=True))):
            need(hit is None, "relocated cache returned a product")
            relocated += 1
        else:
            need(hit and hit[0] == "exact" and digest(hit[1]) == m["output"] and hit[2] == dep,
                 "unexpected normal lookup")
        chosen[i] = request
    expected_all = {s["output"] for row in report["rows"] + [report["edits"]] for s in row}
    need(recorded == expected_all and set(chosen) == set(range(4)) and compatible == {1, 2, 3},
         "expected nine entries, four current commands and three compatible ranges")
    return tuple(chosen[i] for i in range(4)), relocated


def reference(requests):
    return tuple(direct.inspect(r.names, r.dep, HEADER) for r in requests)


def count_reference(requests, counts):
    """Count inspect's actual calls without patching the timed function or global os."""
    def record(path):
        counts["stat"] += 1
        try:
            return os.stat(path)
        except OSError as e:
            if e.errno in (errno.ENOENT, errno.ENOTDIR):
                counts["negative_stat"] += 1
            raise

    def after(fd):
        st = os.fstat(fd)
        # Each accepted fstat follows one full-file read and length check.
        counts.update(read=1, fstat=1, bytes=st.st_size)
        return st

    def tracked(path):
        return SimpleNamespace(stat=lambda: record(path))

    namespace = dict(vars(direct), os=SimpleNamespace(stat=record, fstat=after),
                     dependencies=lambda raw: [tracked(p) for p in dependencies(raw)])
    counted = FunctionType(direct.inspect.__code__, namespace)
    return tuple(counted(r.names, r.dep, tracked(HEADER)) for r in requests)


def measure(requests, rounds):
    baseline = reference(requests)
    stats = {mode: Counter() for mode in MODES}
    need(count_reference(requests, stats["original"]) == baseline, "instrumentation changed result")
    for mode in ("unit", "shared"):
        actual = inspect_all(requests, HEADER, frozen=True, share=mode == "shared", counts=stats[mode])
        need(actual == baseline, "counted replay mismatch")
    # Balanced permutations. No counters, object hashes, manifest selection,
    # output restoration or correctness comparisons inside the timing window.
    implementations = {"original": reference,
                       "unit": lambda r: inspect_all(r, HEADER, frozen=True, share=False),
                       "shared": lambda r: inspect_all(r, HEADER, frozen=True)}
    samples = []
    for i in range(rounds):
        times = {}
        for mode in order(i):
            run = implementations[mode]
            start = monotonic_ns()
            value = run(requests)
            times[mode] = monotonic_ns() - start
            need(value == baseline, "different result or stale inputs")
        samples.append(dict(order=list(order(i)), ns=times))
    need(reference(requests) == baseline, "inputs changed after timing")
    return dict(units=len(requests), searches=sum(len(r.names) for r in requests),
                deps=sum(len(dependencies(r.dep)) for r in requests),
                counts={mode: dict(c) for mode, c in stats.items()},
                samples=samples, timing=summary(samples))


def study(folder, trial, rounds, *, frozen):
    need(frozen is True, "caller must freeze the input tree")
    need(type(rounds) is int and 6 <= rounds <= 120 and rounds % 6 == 0, "expected 6..120 rounds in sixes")
    evidence = verify_regions.load(trial)
    source_pin = digest(trial.read_bytes())
    versions = scripts()
    with chdir(folder):
        before = identity(HEADER.lstat())
        requests, moved = select(evidence)
        full = measure(requests, rounds)
        subset = measure(requests[1:], rounds)
        need(select(evidence) == (requests, moved) and identity(HEADER.lstat()) == before,
             "tree changed during study")
    need(source_pin == digest(trial.read_bytes()) and versions == scripts(), "changed study inputs")
    data = dict(schema=1, scope="direct.inspect", kind=evidence["kind"], trial_sha256=source_pin,
                scripts=versions, relocated=moved, rounds=rounds, four=full, three=subset)
    verify(data, trial)
    return data


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, help="the existing trial's build subdirectory")
    parser.add_argument("output", type=Path, help="a new anonymous JSON file outside the trial tree")
    parser.add_argument("--frozen", action="store_true", required=True,
                        help="all inputs, paths, credentials and mounts are stable until this exits")
    parser.add_argument("--trial", type=Path, default=ROOT/"results/mac-direct.json")
    parser.add_argument("--rounds", type=int, default=12)
    a = parser.parse_args()
    try:
        folder = a.build.resolve(strict=True)
        need(not a.output.exists() and not a.output.is_symlink()
             and not a.output.resolve().is_relative_to(folder.parent), "need a new external output")
        data = study(folder, a.trial.resolve(strict=True), a.rounds, frozen=a.frozen)
        with a.output.open("x", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2, sort_keys=True)
            stream.write("\n")
        for key in ("four", "three"):
            print(key, data[key]["timing"])
    except (OSError, ValueError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
