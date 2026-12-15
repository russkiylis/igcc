#!/usr/bin/env python3
"""Measure installed igcc, including forced cold and forced repeated builds."""
import argparse
from functools import partial
from pathlib import Path
import shutil
import tempfile

from common import measure, run, save, source, timed
from components import workloads


def frontends(root, rounds, candidates):
    for name, command in workloads():
        cc, *flags = command
        args = [*flags, "-o", root / "test.o"]
        cases = {"Debian": partial(timed, cc, *args)}
        for label, path in candidates:
            cases[label] = partial(timed, cc, *args, env={"COMPILER_PATH": path})
        if not candidates:
            cases["igcc"] = partial(timed, "i"+cc, *args,
                                    env={"IGCC_CACHE": "0", "IGCC_LD": "system"})
        yield measure("compile " + name, cases, rounds)


def project(name, root, rounds, jobs):
    opts, target = {
        "zlib": (["-DZLIB_BUILD_EXAMPLES=ON"], "all"),
        "ninja-build": (["-DBUILD_TESTING=OFF"], "ninja"),
        "fmtlib": (["-DFMT_TEST=OFF", "-DFMT_DOC=OFF"], "fmt"),
    }[name]
    src = root / name
    shutil.copytree(source(name), src)
    build = root / ("build-" + name)
    cache = root / ("cache-" + name)
    common = {"CCACHE_DIR": str(cache)}
    tools = {"Debian": ("gcc", "g++"), "igcc": ("igcc", "ig++")}
    for label, (cc, cxx) in tools.items():
        out = build / label
        run("cmake", "-S", src, "-B", out, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=RelWithDebInfo",
            "-DCMAKE_C_COMPILER=/usr/bin/"+cc, "-DCMAKE_CXX_COMPILER=/usr/bin/"+cxx,
            *opts, env=common | {"IGCC_CACHE": "0"})

    def check(out):
        if name == "zlib":
            run("ctest", "--test-dir", out, "--no-tests=error", "--output-on-failure")
        elif name == "ninja-build":
            version = run(out / "ninja", "--version", read=True)
            if not version.startswith("1.12"):
                raise ValueError(version)
        else:
            run("ar", "t", out / "libfmt.a")

    def clean(out):
        run("ninja", "-C", out, "-t", "clean")

    def build_once(label, mode):
        out = build / label
        clean(out)
        if mode == "empty":
            shutil.rmtree(cache, ignore_errors=True)
            cache.mkdir()
        env = common | ({"IGCC_CACHE": "0", "IGCC_LD": "system"} if mode == "core" else {})
        elapsed = timed("ninja", "-C", out, "-j", str(jobs), target, env=env)
        check(out)
        if mode == "empty":
            # The warm test has its own directory, independent of the order in each round.
            stats = run("ccache", "--print-stats", env=env, read=True)
            counters = dict(line.split() for line in stats.splitlines())
            if int(counters["cache_miss"]) == 0:
                raise RuntimeError("No cacheable compilation in empty run")
        return elapsed

    # Separate fixed, populated cache so a shuffled empty-cache trial cannot affect a hit.
    hot = root / ("hot-" + name)
    def warm():
        out = build / "igcc"
        clean(out)
        env = {"CCACHE_DIR": str(hot)}
        elapsed = timed("ninja", "-C", out, "-j", str(jobs), target, env=env)
        check(out)
        return elapsed

    cases = {"Debian": partial(build_once, "Debian", "stock"),
             "igcc-core": partial(build_once, "igcc", "core"),
             "igcc-empty": partial(build_once, "igcc", "empty"),
             "igcc-warm": warm}
    result = measure("rebuild " + name, cases, rounds)
    result["hot_stats"] = dict(line.split() for line in
        run("ccache", "--print-stats", env={"CCACHE_DIR": str(hot)}, read=True).splitlines())
    if int(result["hot_stats"]["direct_cache_hit"]) == 0:
        raise RuntimeError("No direct cache hits in warm build")
    result["sources"] = source(name).name
    result["objects"] = len(list((build / "igcc").rglob("*.o")))
    result["ninja_jobs"] = jobs
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output")
    p.add_argument("--frontends", action="store_true")
    p.add_argument("--candidate", action="append", default=[], help="name=/absolute/COMPILER_PATH")
    p.add_argument("--projects", nargs="*", choices=["zlib", "ninja-build", "fmtlib"])
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--rounds", type=int, default=5)
    args = p.parse_args()
    if not args.frontends and not args.projects:
        p.error("Specify --frontends and/or --projects")
    candidates = [spec.split("=", 1) for spec in args.candidate]
    trials = []
    with tempfile.TemporaryDirectory(dir="/var/tmp", prefix="bench-igcc-") as tmp:
        root = Path(tmp)
        if args.frontends:
            for result in frontends(root, args.rounds, candidates):
                trials.append(result)
                save(args.output, trials)
        for name in args.projects or []:
            trials.append(project(name, root, args.rounds, args.jobs))
            save(args.output, trials)
