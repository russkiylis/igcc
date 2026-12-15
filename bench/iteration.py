#!/usr/bin/env python3
"""Real edit/relink loop, plus a GCC+ccache+mold control for attribution."""
import argparse
from functools import partial
from pathlib import Path
import shutil
import tempfile

from common import measure, run, save, source, timed

p = argparse.ArgumentParser()
p.add_argument("output")
p.add_argument("--rounds", type=int, default=5)
args = p.parse_args()
labels = ["gcc", "gcc-tools", "igcc", "igcc-no-pipe"]

with tempfile.TemporaryDirectory(dir="/var/tmp") as tmp:
    work = Path(tmp)
    source_dir = source("ninja-build")
    original = (source_dir / "src/build.cc").read_text()
    generation = {label: 0 for label in labels}
    tool_info = {}
    for label in labels:
        tree = work / label
        shutil.copytree(source_dir, tree / "src")
        compiler = "/usr/bin/ig++" if label.startswith("igcc") else "/usr/bin/g++"
        opts = []
        if label == "gcc-tools":
            opts = ["-DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/ccache;depend_mode=true",
                    "-DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=mold"]
        run("cmake", "-S", tree / "src", "-B", tree / "build", "-G", "Ninja",
            "-DBUILD_TESTING=OFF", "-DCMAKE_BUILD_TYPE=RelWithDebInfo",
            "-DCMAKE_CXX_COMPILER=" + compiler, *opts,
            env={"CCACHE_DISABLE": "1", "CCACHE_DIR": str(tree / "cache")})

    def build(label, kind):
        tree = work / label
        out = tree / "build"
        cache = tree / "cache"
        if kind == "empty":
            shutil.rmtree(cache, ignore_errors=True)
            cache.mkdir()
        if kind == "edit":
            generation[label] += 1
            n = generation[label]
            # A distinct external symbol makes a cache hit on an earlier
            # version detectable. Never edit the actual source archive.
            (tree / "src/src/build.cc").write_text(original + (
                f'\nextern "C" int igcc_trial_{n}() {{ return {n}; }}\n'))
        else:
            run("ninja", "-C", out, "-t", "clean")
        env = {"CCACHE_DIR": str(cache)}
        if label == "igcc-no-pipe":
            env["IGCC_PIPE"] = "0"
        t = timed("ninja", "-j4", "-C", out, "ninja", env=env)
        binary = out / "ninja"
        if not run(binary, "--version", read=True).startswith("1.12"):
            raise RuntimeError("wrong binary")
        if kind == "edit" and f" igcc_trial_{generation[label]}\n" not in (
                run("nm", binary, read=True) + "\n"):
            raise RuntimeError("stale link")
        comment = run("readelf", "-p", ".comment", binary, read=True)
        if label != "gcc" and "mold" not in comment:
            raise RuntimeError(f"{label} did not use mold: {comment}")
        if "no work to do" not in run("ninja", "-C", out, "-n", "ninja", read=True):
            raise RuntimeError(f"{label} would unexpectedly rebuild an unchanged target")
        tool_info[label] = comment
        return t

    trials = []
    for kind in ["empty", "edit", "warm"]:
        trials.append(measure(kind, {k: partial(build, k, kind) for k in labels}, args.rounds))
        save(args.output, trials, elfs=tool_info, version=source_dir.name)
