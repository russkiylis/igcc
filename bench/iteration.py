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
p.add_argument("--extended", action="store_true",
               help="include GCC with only mold and an edit to a shared C++ header")
args = p.parse_args()
labels = ["gcc", "gcc-tools", "igcc", "igcc-no-pipe"]
steps = ["empty", "edit", "warm"]
if args.extended:
    labels.insert(1, "gcc-mold")
    steps.append("header")


def counters(env):
    data = dict(line.split() for line in run("ccache", "--print-stats", env=env, read=True).splitlines())
    return {key: int(data[key]) for key in ("cache_miss", "direct_cache_hit", "preprocessed_cache_hit")}


def objects(out):
    return {str(f.relative_to(out)): f.stat().st_mtime_ns for f in out.rglob("*.o")}

with tempfile.TemporaryDirectory(dir="/var/tmp") as tmp:
    work = Path(tmp)
    source_dir = source("ninja-build")
    original = (source_dir / "src/build.cc").read_text()
    header = (source_dir / "src/graph.h").read_text()
    generation = {label: 0 for label in labels}
    tool_info = {}
    effects = {}
    for label in labels:
        tree = work / label
        shutil.copytree(source_dir, tree / "src")
        compiler = "/usr/bin/ig++" if label.startswith("igcc") else "/usr/bin/g++"
        opts = []
        if label == "gcc-tools":
            opts = ["-DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/ccache;depend_mode=true",
                    "-DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=mold"]
        elif label == "gcc-mold":
            opts = ["-DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=mold"]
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
        symbol = None
        if kind in ("edit", "header"):
            generation[label] += 1
            n = generation[label]
            # A distinct external symbol makes a cache hit on an earlier
            # version detectable. Never edit the actual source archive.
            if kind == "edit":
                symbol = f"igcc_trial_{n}"
                (tree / "src/src/build.cc").write_text(original + (
                    f'\nextern "C" int {symbol}() {{ return {n}; }}\n'))
            else:
                prefix, guard, suffix = header.rpartition("#endif  // NINJA_GRAPH_H_")
                if not guard or suffix.strip():
                    raise RuntimeError("unknown graph.h guard")
                symbol = f"igcc_header_{n}"
                (tree / "src/src/graph.h").write_text(prefix + (
                    f'extern "C" __attribute__((used)) inline int {symbol}() {{ return {n}; }}\n')
                    + guard + suffix)
        else:
            run("ninja", "-C", out, "-t", "clean")
        env = {"CCACHE_DIR": str(cache)}
        if label == "igcc-no-pipe":
            env["IGCC_PIPE"] = "0"
        previous = objects(out)
        stats = counters(env)
        t = timed("ninja", "-j4", "-C", out, "ninja", env=env)
        after = objects(out)
        changed = sorted(name for name, stamp in after.items() if previous.get(name) != stamp)
        if not changed or (kind == "edit" and
                           (len(changed) != 1 or not changed[0].endswith("/build.cc.o"))):
            raise RuntimeError(f"unexpected rebuilt objects for {kind}: {changed}")
        if kind == "header" and not 1 < len(changed) < len(after):
            raise RuntimeError(f"unexpected graph.h dependency set: {changed}")
        delta = {k: v - stats[k] for k, v in counters(env).items()}
        actual = {"objects": changed, "ccache": delta}
        if effects.setdefault(label, actual) != actual:
            raise RuntimeError(f"variable dependency or cache effects: {kind} {label} {actual}")
        binary = out / "ninja"
        if not run(binary, "--version", read=True).startswith("1.12"):
            raise RuntimeError("wrong binary")
        if symbol and f" {symbol}\n" not in (run("nm", binary, read=True) + "\n"):
            raise RuntimeError("stale link")
        comment = run("readelf", "-p", ".comment", binary, read=True)
        if (label != "gcc") != ("mold" in comment):
            raise RuntimeError(f"{label} unexpected linker: {comment}")
        if "no work to do" not in run("ninja", "-C", out, "-n", "ninja", read=True):
            raise RuntimeError(f"{label} would unexpectedly rebuild an unchanged target")
        tool_info[label] = comment
        return t

    trials = []
    for kind in steps:
        effects = {}
        trial = measure(kind, {k: partial(build, k, kind) for k in labels}, args.rounds)
        if any(v["objects"] != effects["gcc"]["objects"] for v in effects.values()):
            raise RuntimeError(f"differing dependency sets for {kind}")
        trial.update(rebuilt=effects["gcc"]["objects"],
                     counters={k: v["ccache"] for k, v in effects.items()})
        trials.append(trial)
        save(args.output, trials, elfs=tool_info, version=source_dir.name)
