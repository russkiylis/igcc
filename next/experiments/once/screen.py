#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screen libcpp file traversal before considering broader code generation tests."""
from argparse import ArgumentParser
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"siblings"))
from creator import compiler, digest, group, prefixes, require, unpack
from driver import ENV, TIMEOUT, Job

REFERENCE = Path("/usr/lib/igcc/toolchains/16/bin/g++")
KEYS = ("checks", "all", "indexed", "imports", "marks", "late", "link_walks")
COUNTERS = re.compile(rb"^igcc-once((?: [0-9]+){7})\n", re.M)
CASES = ("mixed", "dense", "settings.cpp", "messagemanager.cpp", "lexer")


def files(root, n=4096):
    folder = root/"synth"
    folder.mkdir()
    for i in range(n):
        with (folder/f"h{i}.h").open("w") as f:
            f.write(f"#pragma once\nstruct T{i} {{ int x; }};\n")
        (folder/f"g{i}.h").write_text(f"#ifndef GUARD{i}\n#define GUARD{i}\nstruct X{i} {{int a;}};\n#endif\n")
    for key, letter in (("mixed", "g"), ("dense", "h")):
        p = folder/(key+".cpp")
        p.write_text('#include "h0.h"\n'+"".join(f'#include "{letter}{i}.h"\n' for i in range(1, n)))
        yield key, Job(folder, p, folder, ["-std=c++20"], 0)


def cases(root, archive):
    unpack(root, archive)
    yield from files(root)
    jobs, _ = group(root, "lua")
    for filename in ("settings.cpp", "messagemanager.cpp"):
        job, = (j for j in jobs if j.source.name == filename)
        yield filename, job
    yield "lexer", group(root, "lexer")[0][0]


def preprocess(job, tool, action, output):
    env = dict(ENV)
    if action:
        env["IGCC_EXPERIMENT_ONCE"] = action
    args = [tool, *job.flags, "-E", job.source, "-o", output]
    if output != "/dev/null":
        args[1:1] = ["-MD", "-MF", job.dep, "-MT", job.target]
    start = monotonic_ns()
    r = subprocess.run(args, cwd=job.cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT)
    elapsed = monotonic_ns()-start
    require(r.returncode == 0 and not r.stdout, r.stderr[:400])
    if output == "/dev/null":
        require(not r.stderr, r.stderr[:400])
        return elapsed
    stderr = r.stderr
    counters = None
    if action == "check":
        hit, = COUNTERS.findall(stderr)
        counters = dict(zip(KEYS, map(int, hit.split())))
        stderr = COUNTERS.sub(b"", stderr)
    data = output.read_bytes()
    dependencies = job.dep.read_bytes()
    require(data and dependencies, "empty preprocessed output")
    output.unlink()
    job.dep.unlink()
    return dict(out=digest(data), deps=digest(dependencies), stderr=digest(stderr), size=len(data)), counters


def measure(job, tool, pairs):
    # No instrumentation or disk output in the speed screen.
    doc = dict(source=digest(job.source.read_bytes()), pairs=[])
    for i in range(pairs):
        order = ["control", "index"] if i % 2 == 0 else ["index", "control"]
        row = dict(order=order)
        for side in order:
            row[side] = preprocess(job, tool, "on" if side == "index" else None, "/dev/null")
        doc["pairs"].append(row)
    # Counts in check mode inspect the full candidate lists, even when
    # ordinary GCC would stop at its first equal file. Never time that mode.
    path = job.out/"unit.ii"
    for label, exe, mode in [("control", tool, None), ("index", tool, "on"),
                             ("check", tool, "check"), ("released", REFERENCE, None)]:
        doc[label+"_outputs"], counts = preprocess(job, exe, mode, path)
        require(doc[label+"_outputs"] == doc["control_outputs"], "changed preprocessing")
        if counts is not None:
            doc["counts"] = counts
    return doc


def times(d):
    return [median(r[side] for r in d["pairs"])/1e6 for side in ("control", "index")]


def show(name, d):
    a, b = times(d)
    print(f"{name}: {a:.2f} -> {b:.2f} ms, {a/b:.3f}x, visits {d['counts']['all']} -> "
          f"{d['counts']['indexed']}, extra {d['counts']['link_walks']}", flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--pairs", choices=(2, 4, 8, 12, 20, 32), default=12, type=int)
    args = cli.parse_args()
    require(not args.output.exists(), "report exists")
    doc = dict(format=1, script=digest(Path(__file__).read_bytes()), pairs=args.pairs,
               compiler=compiler(args.tool), reference=compiler(REFERENCE), archive=prefixes.ARCHIVE_SHA,
               jobs=1, cases={})
    with TemporaryDirectory() as tmp:
        for name, job in cases(Path(tmp).resolve(), args.archive.absolute()):
            item = measure(job, args.tool.absolute(), args.pairs)
            show(name, item)
            doc["cases"][name] = item
    with args.output.open("x") as f:
        json.dump(doc, f, indent=2, sort_keys=True)
        f.write("\n")
