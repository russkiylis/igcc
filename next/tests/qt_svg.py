#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay the Qt SVG group which had a worse total in the full parallel build."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import gzip
import json
import os
from pathlib import Path
from statistics import median
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from qt_build import compare, inputs, require, save, sha
from objects import invocation

DRIVERS = ("gcc", "igcc")
ORDERS = [list(DRIVERS[::step]) for step in (1, -1, -1, 1)]


def names_for(rows):
    keys = sorted(k for k in rows if k.startswith("qtsvg/") and k.endswith(".o"))
    require(len(keys) == len(set(keys)) == 41, "wrong SVG group")
    return keys


def sources(folder):
    return {d: folder/f"real-{d}-summary.json" for d in DRIVERS}


def verify(result, folder):
    files = sources(folder)
    compare(list(files.values()))
    times = json.loads(gzip.decompress((folder/"intervals.json.gz").read_bytes()))
    require(result["schema"] == 1 and result["jobs"] == 10
            and result["summaries"] == {d: sha(p) for d, p in files.items()}
            and set(result["objects"]) == set(DRIVERS), "different compilers or parallelism")
    objects = result["objects"]
    for d in DRIVERS:
        require(sorted(objects[d]) == names_for(times[d])
                and all(len(bytes.fromhex(v)) == 32 and len(v) == 64 for v in objects[d].values()),
                "wrong measured objects")
    require(len(result["runs"]) == len(ORDERS), "wrong round count")
    for order, trial in zip(ORDERS, result["runs"], strict=True):
        require([r["driver"] for r in trial] == order, "wrong order")
        for r in trial:
            require(type(r["ns"]) is int and r["ns"] > 0 and
                    r["objects"] == digest(objects[r["driver"]]), "replay mismatch")
    elapsed = {d: [r["ns"]/1e9 for rnd in result["runs"] for r in rnd if r["driver"] == d]
               for d in DRIVERS}
    for d, values in elapsed.items():
        print(d, [round(t, 3) for t in values], "median seconds", round(median(values), 3))
    print("ratio of medians", round(median(elapsed["gcc"])/median(elapsed["igcc"]), 4))


def digest(mapping):
    return sha256(json.dumps(mapping, sort_keys=True).encode()).hexdigest()


def measure(build, tools, tmp):
    require(os.geteuid() != 0, "use an isolated unprivileged build account")
    build = build.resolve(strict=True)
    files = sources(build/"results")
    compare(list(files.values()))
    commands, objects, envs, dirs = {}, {}, {}, {}
    for d, path in files.items():
        info = json.loads(path.read_bytes())
        envs[d], drivers, ident = inputs(tools, d, 10)
        root = dirs[d] = build/("real-"+d)
        db = root/"compile_commands.json"
        require(info["target"] == "all" and info["jobs"] == 10 and ident == info["package"]
                and sha(db) == info["database"], "changed build")
        rows = json.loads(db.read_bytes())
        keys = names_for(row["output"] for row in rows)
        table = {row["output"]: row for row in rows}
        compilers = {driver: driver for driver in drivers[:2]}
        commands[d], objects[d] = {}, {}
        for i, key in enumerate(keys):
            cmd = invocation(table[key], root, tmp/f"{i}.o", compilers)
            require((root/key).resolve(strict=True).is_relative_to(root), "unexpected output")
            commands[d][key] = cmd
            objects[d][key] = sha(root/key)
    require(list(commands["gcc"]) == list(commands["igcc"]), "different SVG objects")
    runs = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        for order in ORDERS:
            pair = []
            for d in order:
                def compile_one(cmd):
                    completed = run(cmd, cwd=dirs[d], env=envs[d], capture_output=True, timeout=600)
                    require(completed.returncode == 0, (cmd[-1], completed.stderr[-300:]))

                start = perf_counter_ns()
                list(pool.map(compile_one, commands[d].values()))
                ns = perf_counter_ns() - start
                collected = {}
                for i, key in enumerate(commands[d]):
                    output = tmp/f"{i}.o"
                    collected[key] = sha(output)
                    output.unlink()
                require(collected == objects[d], (d, "different outputs",
                                                  [k for k in collected if collected[k] != objects[d][k]][:4]))
                print(d, round(ns/1e9, 3), flush=True)
                pair.append(dict(driver=d, ns=ns, objects=digest(collected)))
            runs.append(pair)
    return dict(schema=1, jobs=10, summaries={d: sha(p) for d, p in files.items()}, objects=objects, runs=runs)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--build", type=Path)
    parser.add_argument("--tools", type=Path)
    options = parser.parse_args()
    if options.build:
        require(options.tools and not options.report.exists(), "specify compiler tools and a new report")
        with TemporaryDirectory() as scratch:
            result = measure(options.build, options.tools, Path(scratch))
        save(options.report, result)
    else:
        verify(json.loads(options.report.read_bytes()), options.report.parent)
