#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Frozen four-command get batches followed by traced fills and fresh controls."""
from argparse import ArgumentParser
from contextlib import chdir
import json
import os
from pathlib import Path
import sys
from time import monotonic_ns as clock
from types import FunctionType

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT)]
try:
    import direct
    import shared
    import trial
    from store import canonical, digest, identity, need, read
finally:
    del sys.path[:2]


def instrument(function, inspect):
    # Same bytecode and globals as the real direct.get/put except the local
    # inspection hook. No module mutation and no state surviving this call.
    return FunctionType(function.__code__, dict(vars(direct), inspect=inspect))


def action(tool, i):
    command = tool.command(i, False)
    key = digest(canonical([str(Path.cwd()), command, tool.env, tool.identities]))
    return digest(canonical([key, digest(read(Path("../src")/trial.FILES[i])[0])]))


def lookup(tool, pooled):
    """No writes, compiler invocations or callbacks into the build while pooled."""
    header = tool.source
    state = None
    calls = 0
    elapsed = 0

    def inspect(names, dep, selected):
        nonlocal state, calls, elapsed
        need(selected == header, "different selected file")
        calls += 1
        start = clock()
        if pooled:
            if state is None:
                state = shared._Batch(header, None)
            answer = state.inspect(shared.Request(names, dep))
        else:
            answer = direct.inspect(names, dep, selected)
        elapsed += clock() - start
        return answer

    get = instrument(direct.get, inspect)
    jobs = []
    try:
        for i in range(len(trial.FILES)):
            key = action(tool, i)
            old = calls
            hit = get(tool.folder, key, header)
            # In this fixture every miss is cold or rejected by the raw
            # range gate BEFORE inspection. A late mismatch invalidates the
            # experiment instead of starting a second inspection on the miss.
            need(calls - old == int(hit is not None), "unexpected late miss or duplicate check")
            jobs.append((key, hit))
    finally:
        state = None
    return jobs, calls, elapsed


def publish(tool, i, key, hit):
    calls = 0

    def inspect(names, dep, selected):
        nonlocal calls
        calls += 1
        need(calls == 1, "duplicate input inspection on fill")
        return direct.inspect(names, dep, selected)

    put = instrument(direct.put, inspect)
    begin = clock()
    if hit is None:
        decision = "miss"
        full, output, dep, events = tool.compile(i, False)
        put(tool.folder, key, dep, tool.source, events, read(Path("search"))[0], output)
    else:
        full = 0
        decision, output, dep = hit
        tool.output.write_bytes(output)
        Path("file.d").write_bytes(dep)
    elapsed = clock() - begin
    need(calls == int(hit is None), "unexpected fill check count")
    need(tool.output.read_bytes() == output and Path("file.d").read_bytes() == dep, "output restore")
    # Outside the candidate timing. Fresh ordinary compiler, identical cwd and flags.
    control, expected, expected_dep, _ = tool.compile(i, True)
    need((output, dep) == (expected, expected_dep), "product or depfile differs from fresh control")
    return dict(decision=decision, publish_ns=elapsed, trace_ns=full, control_ns=control,
                fill_checks=calls, output=digest(output), deps=digest(dep))


def version(tool, amount, mode):
    data = trial.configuration(amount)
    tool.source.write_bytes(data)
    before = tool.source.lstat()
    start = clock()
    jobs, calls, checks = lookup(tool, mode == "shared")
    lookups = clock() - start
    need(identity(tool.source.lstat()) == identity(before), "selected input changed during lookup")
    # Every lookup is complete and its batch has been discarded. Only now
    # can a trace, output, cache entry or independent control be generated.
    outputs = [publish(tool, i, key, hit) for i, (key, hit) in enumerate(jobs)]
    # ctime alone can drift after the lookup on macOS when the newly created
    # file receives com.apple.provenance. Keep the strict within-read checks.
    actual, after = read(tool.source)
    fields = ("st_dev", "st_ino", "st_mode", "st_nlink", "st_uid", "st_gid", "st_size", "st_mtime_ns")
    need(actual == data and all(getattr(before, f) == getattr(after, f) for f in fields), "unexpected edit")
    return dict(amount=amount, lookup_ns=lookups, inspection_ns=checks, get_checks=calls,
                candidate_ns=lookups + sum(x["publish_ns"] for x in outputs), outputs=outputs)


def run(control, traced, source, root, sysroot, private, pairs=2):
    need(type(pairs) is int and 1 <= pairs <= 6, "expected 1..6 pairs")
    need(not root.exists() and not root.is_symlink() and not root.is_relative_to(source),
         "expected a new directory outside the source")
    root.mkdir(mode=0o700)
    active = root/"current"
    inputs = {n: digest(read(source/n)[0]) for n in trial.FILES}
    series = []
    first = None
    for pair in range(pairs):
        for mode in (("original", "shared") if pair % 2 == 0 else ("shared", "original")):
            need(inputs == {n: digest(read(source/n)[0]) for n in trial.FILES}, "source changed")
            trial.prepare(source, active)
            with chdir(active/"build"):
                tool = trial.Tool(control, traced, sysroot, private, fast=True)
                commands = {name: {role: digest(canonical([tool.command(i, base), tool.env]))
                                   for role, base in (("base", True), ("trial", False))}
                            for i, name in enumerate(trial.FILES)}
                context = dict(images=tool.identities, commands=commands, inputs=inputs,
                               cwd=digest(os.fsencode(Path.cwd())),
                               kind="assembly" if tool.cross else "object")
                if first is None:
                    first = context
                need(first == context, "different command or inputs")
                versions = []
                for v, amount in enumerate(trial.VALUES):
                    row = version(tool, amount, mode)
                    expected = (["miss"]*4 if v == 0 else ["exact"]*4 if v == 4
                                else ["miss", "skipped", "skipped", "skipped"])
                    need([s["decision"] for s in row["outputs"]] == expected, "unexpected decision")
                    if series:
                        old = series[0]["versions"][v]["outputs"]
                        need([(s["output"], s["deps"]) for s in old] ==
                             [(s["output"], s["deps"]) for s in row["outputs"]], "different series")
                    versions.append(row)
                    print("pair", pair + 1, mode, amount, "verified", flush=True)
                need(sum(p.is_dir() for p in tool.folder.iterdir()) == 7, "unexpected entry count")
            # Both implementations must see precisely the same absolute cwd.
            # Never return to a previous series after moving it aside.
            active.rename(root/f"pair-{pair+1}-{mode}")
            series.append(dict(mode=mode, versions=versions))
    scripts = {p.name: digest(p.read_bytes()) for p in
               (Path(__file__), HERE/"shared.py", ROOT/"trial.py", ROOT/"store.py", ROOT/"direct.py")}
    return dict(schema=1, scope="direct.get+publish", pairs=pairs, scripts=scripts, series=series, **first)


def main():
    cli = ArgumentParser(description=__doc__)
    for name in ("control", "traced", "source", "work"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--sysroot", type=Path)
    cli.add_argument("--private", type=Path)
    cli.add_argument("--pairs", type=int, default=2)
    cli.add_argument("--frozen", action="store_true", required=True,
                     help="all sources, searches and toolchains are stable throughout each version")
    a = cli.parse_args()
    root = a.work.resolve()
    data = run(a.control.resolve(strict=True), a.traced.resolve(strict=True), a.source.resolve(strict=True),
               root, a.sysroot and a.sysroot.resolve(strict=True), a.private and a.private.resolve(strict=True),
               a.pairs)
    with (root/"report.json").open("x", encoding="utf-8") as output:
        json.dump(data, output, indent=2, sort_keys=True)
        output.write("\n")


if __name__ == "__main__":
    main()
