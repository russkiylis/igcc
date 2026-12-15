#!/usr/bin/env python3
"""Individual component trials, separate from the user-facing benchmark."""
import argparse
from functools import partial
from pathlib import Path
import tempfile

from common import measure, run, save, source, timed
from components import workloads, allocators


def pipe_trials(d, rounds, candidate):
    env = {"COMPILER_PATH": str(candidate)} if candidate else {}
    for name, command in workloads():
        def trial(flags):
            return timed(*command, *flags, "-o", d/"test.o", env=env)
        yield measure("pipe "+name, {"default": partial(trial, []),
                                      "pipe": partial(trial, ["-pipe"])}, rounds)


def link_project(d, rounds):
    out = d / "ninja"
    run("cmake", "-G", "Ninja", "-S", source("ninja-build"), "-B", out,
        "-DBUILD_TESTING=OFF", "-DCMAKE_BUILD_TYPE=RelWithDebInfo")
    run("ninja", "-C", out, "-j4", "ninja")
    objects = sorted(out.glob("CMakeFiles/**/*.cc.o"))
    if len(objects) < 10:
        raise RuntimeError("unexpected Ninja object layout")
    def link(ld):
        elapsed = timed("g++", "-O2", "-g", "-DNDEBUG", "-fuse-ld="+ld,
                        *objects, "-o", d / "test")
        if run(d / "test", "--version", read=True) != run(out / "ninja", "--version", read=True):
            raise RuntimeError(ld)
        return elapsed
    result = measure("link Ninja", {ld: partial(link, ld)
                     for ld in ("bfd", "gold", "lld", "mold")}, rounds)
    result.update(objects=len(objects), bytes=sum(p.stat().st_size for p in objects))
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output")
    p.add_argument("--rounds", type=int, default=5)
    p.add_argument("--candidate", type=Path)
    p.add_argument("--allocators", action="store_true")
    p.add_argument("--ninja", action="store_true")
    p.add_argument("--pipe", action="store_true")
    args = p.parse_args()
    trials = []
    with tempfile.TemporaryDirectory(dir="/var/tmp") as tmp:
        root = Path(tmp)
        if args.ninja:
            trials.append(link_project(root, max(9, args.rounds)))
            save(args.output, trials)
        if args.pipe:
            trials.extend(pipe_trials(root, args.rounds, args.candidate))
            save(args.output, trials)
        if args.allocators:
            trials.extend(allocators(root, args.rounds))
            save(args.output, trials)
