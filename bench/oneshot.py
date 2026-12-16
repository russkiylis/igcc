#!/usr/bin/env python3
"""Compile, assemble and link a C++ program in a single compiler invocation."""
import argparse
from functools import partial
import hashlib
from pathlib import Path
import tempfile

from common import ROOT, measure, run, save, timed

p = argparse.ArgumentParser()
p.add_argument("output")
p.add_argument("--rounds", type=int, default=7)
args = p.parse_args()
results = []
with tempfile.TemporaryDirectory() as tmp:
    out = Path(tmp) / "app"
    for name, flags in [("Debug", ["-O0", "-g"]), ("Release", ["-O2"])]:
        programs = {"GCC": ("g++", [], {}), "GCC -pipe": ("g++", ["-pipe"], {}),
                    "igcc": ("ig++", [], {})}
        if name == "Debug":
            programs["igcc-no-pipe"] = ("ig++", [], {"IGCC_PIPE": "0"})
        else:
            programs["igcc -pipe"] = ("ig++", ["-pipe"], {})
        hashes = {k: set() for k in programs}
        def build(label):
            cc, extra, env = programs[label]
            elapsed = timed(cc, "-std=c++20", "-I/usr/include/eigen3", "-frandom-seed=igcc",
                            *flags, *extra, ROOT/"oneshot.cpp", "-o", out,
                            env={"IGCC_CACHE": "0", **env})
            run(out)
            hashes[label].add(hashlib.sha256(out.read_bytes()).hexdigest())
            return elapsed
        row = measure(name, {k: partial(build, k) for k in programs}, args.rounds)
        row["elf_sha256"] = {k: sorted(v) for k, v in hashes.items()}
        results.append(row)
        save(args.output, results)
        if len(set.union(*hashes.values())) != 1:
            raise RuntimeError(f"{name}: executable bytes changed")
