#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cold, serial C++ object builds. One full prefix cost per new family."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"resume"))
import build_test
from driver import Job, Parent, compiler, digest, require, run

PREFIX = b'#include "stable.hpp"\n'


def stage(parent, path):
    base = path.name.encode("ascii")
    require(4 < len(base) < 256 and base.endswith(b".cpp"), "expected short .cpp basename")
    packet = b"s" + bytes([len(base)]) + base
    require(parent.proc.stdin.write(packet) == len(packet), "request size")


def files(base, mode, tool, count):
    src = base/"project"
    if mode == "small":
        src.mkdir()
        (src/"stable.hpp").write_bytes(
            b"#pragma once\n#include <array>\n#include <string>\n#include <vector>\n"
            b"namespace common { template<int N> int f(int x){return x*N;} }\n")
        names = ["a.cpp", "long-module.cpp", "third_0.cpp"]
        for i, name in enumerate(names):
            (src/name).write_bytes(PREFIX + f"""
namespace ns_{i} {{
const char *path_{i} = __FILE__;
const char *base_{i} = __BASE_FILE__;
const char *leaf_{i} = __FILE_NAME__;
std::string label_{i} = "unit-{i}";
int f(int x) {{ return common::f<{i+3}>(x); }}
}}
""".encode())
        return src, [src/n for n in names], ["-std=c++20", "-Og"]
    project = build_test.fixture.Project(src, "qt", count+1)
    project.create()
    folder = build_test.configure(base, src, tool, False)
    sources = sorted(src.glob("channel*.cpp"))
    require(len(sources) == count, "channel count")
    commands = [build_test.ninja_command(folder, tool, p, "CMakeFiles/channels.dir/"+p.name+".o", False)
                for p in sources]
    flags = commands[0][1]
    require(all(opts == flags for args, opts in commands), "different flags")
    return folder, sources, flags


def cold(jobs, tool, reuse):
    values = []
    start = monotonic_ns()
    if reuse:
        with Parent(jobs[0], tool) as parent:
            setup, rss, tokens = parent.setup_ns, parent.rss_kib, parent.tokens
            for job in jobs:
                stage(parent, job.source)
                product = parent.compile()
                product.success()
                values.append(product)
    else:
        for job in jobs:
            values.append(job.direct(tool).success())
    elapsed = monotonic_ns() - start
    details = dict(ns=elapsed)
    if reuse:
        details.update(setup_ns=setup, rss_kib=rss, tokens=tokens)
    details["units"] = [dict(ns=p.elapsed, **p.signatures(), **p.detail) for p in values]
    return details, values


def trial(base, mode, tool, ref, count, rounds):
    cwd, paths, flags = files(base, mode, tool, count)
    require(all(p.read_bytes().startswith(PREFIX) for p in paths), "different prefix")
    jobs = [Job(cwd, p, base, flags, len(PREFIX)) for p in paths]
    data = dict(format=1, mode=mode, compiler=compiler(tool), reference=compiler(ref), jobs=1,
                pch=False, unity=False, source=[digest(p.read_bytes()) for p in paths],
                rounds=[], headers=digest((paths[0].parent/"stable.hpp").read_bytes()))
    for i in range(rounds):
        order = ["direct", "family"] if i % 2 else ["family", "direct"]
        result = dict(order=order)
        products = {}
        for side in order:
            result[side], products[side] = cold(jobs, tool, side == "family")
            print(mode, i, side, round(result[side]["ns"]/1e9, 3), flush=True)
        for job, a, b in zip(jobs, products["direct"], products["family"]):
            if a.obj != b.obj:
                for key, value in (("direct", a.obj), ("family", b.obj)):
                    path = base/(key + ".o")
                    path.write_bytes(value)
                    strings = run(["strings", path], base).stdout.splitlines()
                    print(key, job.source.name, len(value),
                          [s[:120] for s in strings if b".cpp" in s][:7], flush=True)
            a.check(b)
            if mode == "small":
                require(bytes(job.source) in b.obj and job.source.name.encode() in b.obj,
                        "wrong filename in product")
        require(len({p.signatures()["obj"] for p in products["family"]}) == len(paths), "duplicate output")
        data["rounds"].append(result)
    reference, outputs = cold(jobs, ref, False)
    for a, b in zip(outputs, products["family"]):
        a.check(b)
    data["reference_units"] = reference["units"]
    direct, family = (median(r[tag]["ns"] for r in data["rounds"]) for tag in ("direct", "family"))
    print(f"{mode}: {len(paths)} objects, {direct/1e9:.3f} -> {family/1e9:.3f} s, {direct/family:.3f}x")
    return data


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("ref", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--count", type=int, choices=(8, 16, 32), default=8)
    cli.add_argument("--mode", choices=("small", "qt"), default="small")
    cli.add_argument("--rounds", type=int, choices=(1, 2, 4, 6), default=1)
    args = cli.parse_args()
    require(not args.out.exists(), "output exists")
    with TemporaryDirectory() as tmp:
        doc = trial(Path(tmp).resolve(), args.mode, args.tool.absolute(), args.ref.absolute(),
                    args.count, args.rounds)
        with args.out.open("x") as f:
            json.dump(doc, f, indent=2, sort_keys=True)
            f.write("\n")
