#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time direct.get/put with fixed compiler products on fresh, matched Qt inputs."""
from argparse import ArgumentParser
from contextlib import chdir
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns as clock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
try:
    import checks
    import direct
    import trial
    from store import canonical, digest, need, read
finally:
    del sys.path[:2]

# Each version is followed by independent fresh compilation comparisons.
STEPS = (("initial", 311, 0), ("header", 317, 0), ("restore", 311, 0),
         ("body3", 311, 3), ("body5", 311, 5), ("return3", 311, 3))


def action(tool, i):
    key = digest(canonical([str(Path.cwd()), tool.command(i, False), tool.env, tool.identities]))
    return digest(canonical([key, digest(read(Path("../src")/trial.FILES[i])[0])]))


def prepare_inputs(tool, step, idx):
    # No result from the timed code reaches the compiler. Both implementations
    # receive the same bytes and exactly the same known prior cache state.
    decision = ("miss" if step in ("initial", "body3", "body5") or step == "header" and not idx
                else "skipped" if step == "header" else "exact")
    key = action(tool, idx)
    packet = None
    if decision == "miss":
        _, output, dep, events = tool.compile(idx, False)
        packet = (key, dep, tool.source, events, read(Path("search"))[0], output)
    _, expected, deps, _ = tool.compile(idx, True)
    if packet is not None:
        need((output, dep) == (expected, deps), "traced bytes differ from clean compiler")
    return key, (decision, expected, deps), packet


def snapshot(folder):
    # These are newly generated private outputs. Compare every byte, ignoring
    # creation metadata such as macOS provenance xattrs. Input checks stay strict.
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def one(tool, jobs, folder, inspector):
    calls = elapsed = 0

    def check(*args):
        nonlocal calls, elapsed
        start = clock()
        answer = inspector(*args)
        elapsed += clock() - start
        calls += 1
        return answer

    get, put = checks.bind(direct.get, check), checks.bind(direct.put, check)
    lookups = fills = 0
    for key, expected, packet in jobs:
        previous = calls
        start = clock()
        hit = get(tool.folder, key, tool.source)
        lookups += clock() - start
        if packet is None:
            need(hit == expected, "cached decision, product or depfile differs")
        else:
            need(hit is None and calls == previous, "expected a miss before inspection")
            start = clock()
            put(folder, *packet)
            fills += clock() - start
        need(calls == previous + 1, "duplicate or missing inspection")
    return dict(get_ns=lookups, put_ns=fills, inspect_ns=elapsed, checks=calls)


def measure_version(tool, step, jobs, rounds, accelerated):
    samples = []
    for i in range(rounds):
        order = ["original", "readset"][::1 if i % 2 == 0 else -1]
        row = {"order": order}
        with TemporaryDirectory(dir=tool.folder) as tmp:
            folders = {name: Path(tmp)/name for name in order}
            for p in folders.values():
                p.mkdir(mode=0o700)
            for name in order:
                implementation = direct.inspect if name == "original" else accelerated
                row[name] = one(tool, jobs, folders[name], implementation)
            # Compare all stored metadata, link targets, logs and payloads
            # after both measurements. Each arm wrote into a fresh directory.
            need(snapshot(folders["original"]) == snapshot(folders["readset"]), "different cache contents")
            if i == 0:
                for key, (_, expected, deps), packet in jobs:
                    if packet is not None:
                        for folder in folders.values():
                            need(direct.get(folder, key, tool.source) == ("exact", expected, deps),
                                 "entry not readable by original lookup")
        samples.append(row)
    # Publish only to the private seed cache after all pairs. Every lookup
    # above saw exactly the same history, independent of execution order.
    for _, _, packet in jobs:
        if packet is not None:
            direct.put(tool.folder, *packet)
    results = [dict(decision=decision, output=digest(output), deps=digest(deps))
               for _, (decision, output, deps), _ in jobs]
    return dict(step=step, results=results, samples=samples)


def run(control, traced, source, root, sysroot=None, private=None, rounds=12, cc="cc"):
    need(type(rounds) is int and rounds in range(2, 33, 2), "use an even 2..32 rounds")
    need(not root.exists() and not root.is_symlink() and not root.is_relative_to(source),
         "need a fresh private root outside the inputs")
    inputs = {name: digest(read(source/name)[0]) for name in trial.FILES}
    body = trial.prepare(source, root)
    accelerated = checks.inspector(checks.build(root, cc), frozen=True)
    rows = []
    with chdir(root/"build"):
        tool = trial.Tool(control, traced, sysroot, private, fast=True)
        target = Path("../src")/trial.FILES[0]
        commands = {name: {role: digest(canonical([tool.command(i, base), tool.env]))
                           for role, base in (("base", True), ("trial", False))}
                    for i, name in enumerate(trial.FILES)}
        for step, value, delta in STEPS:
            current = body
            if delta:
                current = body.replace(b" + amount;", f" + amount + {delta};".encode())
                need(current != body, "body fixture changed")
                target.write_bytes(current)
            else:
                tool.source.write_bytes(trial.configuration(value))
            jobs = [prepare_inputs(tool, step, i) for i in range(1 if delta else 4)]
            rows.append(measure_version(tool, step, jobs, rounds, accelerated))
            need(read(target)[0] == current and read(tool.source)[0] == trial.configuration(value),
                 "input changed")
            print(step, "verified", flush=True)
        need(sum(p.is_dir() for p in tool.folder.iterdir()) == 7, "unexpected seed cache")
        paths = (HERE/"scan.c", HERE/"checks.py", HERE/"measure.py",
                 HERE.parent/"trial.py", HERE.parent/"store.py", HERE.parent/"direct.py")
        return dict(schema=1, kind="assembly" if tool.cross else "object", rounds=rounds,
                    scripts={p.name: digest(p.read_bytes()) for p in paths}, inputs=inputs,
                    commands=commands, cwd=digest(os.fsencode(Path.cwd())), images=tool.identities, rows=rows)


def main():
    cli = ArgumentParser(description=__doc__)
    for name in ("control", "traced", "source", "work"):
        cli.add_argument(name, type=Path)
    for key in ("sysroot", "private"):
        cli.add_argument("--" + key, type=Path)
    cli.add_argument("--rounds", type=int, default=12)
    cli.add_argument("--cc", default="cc")
    cli.add_argument("--frozen", required=True, action="store_true",
                     help="all inputs and search paths stay fixed during each version")
    a = cli.parse_args()
    data = run(a.control.resolve(strict=True), a.traced.resolve(strict=True), a.source.resolve(strict=True),
               a.work.resolve(), a.sysroot and a.sysroot.resolve(strict=True),
               a.private and a.private.resolve(strict=True), a.rounds, a.cc)
    with (a.work/"report.json").open("x", encoding="utf-8") as output:
        json.dump(data, output, indent=2, sort_keys=True)
        output.write("\n")


if __name__ == "__main__":
    main()
