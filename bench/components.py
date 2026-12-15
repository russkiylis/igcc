#!/usr/bin/env python3
"""Compare launcher runtimes, linkers and allocation libraries on the same VM."""
import argparse
from functools import partial
import os
from pathlib import Path
import tempfile

from common import run, timed, measure, save, source


def language(d, rounds, extended=False):
    # Exact same argv forwarding operation. Does not claim a language ranking.
    src = d / "exec.c"
    src.write_text("#include <unistd.h>\nint main(int n, char** v){"
                   "return n>1 ? execv(v[1], v+1) : 1;}\n")
    for c, exe in (("gcc", "c"), ("g++", "cxx")):
        run(c, "-O3", "-s", src, "-o", d / exe)
    dispatch = {"direct": [], "C": [d / "c"], "C++": [d / "cxx"],
                "dash": ["dash", "-c", 'exec "$@"', "--"],
                "Python": ["python3", "-c", "import os,sys;os.execv(sys.argv[1],sys.argv[1:])"]}
    if extended:
        run("gcc", "-O3", "-s", "-static-pie", src, "-o", d/"static")
        run("clang-19", "-O3", "-s", src, "-o", d/"clang")
        run("gcc", "-nostdlib", "-static", "-s", "-Wl,-z,noexecstack",
            Path(__file__).with_name("dispatch.S"), "-o", d/"asm")
        dispatch.update({"static glibc C": [d/"static"], "Clang C": [d/"clang"],
                         "AArch64 asm": [d/"asm"]})
        for prefix in dispatch.values():
            check = run(*prefix, "/usr/bin/printenv", "IGCC_PROBE",
                        env={"IGCC_PROBE": "pass"}, read=True)
            if check != "pass":
                raise RuntimeError(f"bad environment forwarding via {prefix}")
    def batch(prefix):
        return sum(timed(*prefix, "/usr/bin/true") for _ in range(25)) / 25
    yield measure("exec true (25 calls/round)", {k: partial(batch, p)
                  for k, p in dispatch.items()}, rounds)


def linkers(d, rounds):
    (d / "main.c").write_text("int main(void){return 0;}\n")
    run("gcc", "-c", "main.c", cwd=d)
    objs = []
    for i in range(64):
        # 128 symbols in each relocatable file. All links use exactly the same files.
        (d / "func.c").write_text("".join(
            f"int fn_{i}_{k}(int a){{return a+{k};}}\n" for k in range(128)))
        run("gcc", "-g", "-ffunction-sections", "-c", "func.c", "-o", f"f{i}.o", cwd=d)
        objs.append(f"f{i}.o")
    archive = run("g++", "-print-file-name=libstdc++.a", read=True)
    out = d / "app"
    def link(ld, args):
        t = timed("gcc", "-fuse-ld=" + ld, "main.o", *args, "-o", out, cwd=d)
        run(out)
        return t
    for kind, args in [("1 tiny object", []), ("9 objects", objs[:8]),
                       ("65 objects", objs),
                       ("whole libstdc++.a", ["-Wl,--whole-archive", archive,
                                             "-Wl,--no-whole-archive", "-lm"])]:
        yield measure("link " + kind, {k: partial(link, k, args)
                      for k in ("bfd", "gold", "lld", "mold")}, rounds)


def workloads():
    fmt = source("fmtlib")
    zlib = source("zlib")
    ninja = source("ninja-build")
    yield "zlib", ["gcc", "-O2", "-c", zlib / "deflate.c"]
    yield "ninja", ["g++", "-std=c++17", "-O0", "-g", "-c", ninja / "src/build.cc"]
    yield "fmt", ["g++", "-std=c++20", "-O2", "-I", fmt / "include", "-c", fmt / "src/format.cc"]


def allocators(d, rounds):
    allocs = {"glibc": {}, "jemalloc": {"LD_PRELOAD": "libjemalloc.so.2"},
              "mimalloc": {"LD_PRELOAD": "libmimalloc.so.3"},
              "tcmalloc": {"LD_PRELOAD": "libtcmalloc_minimal.so.4"}}
    for name, args in workloads():
        # Explicit experiment only. igcc never sets LD_PRELOAD.
        yield measure("malloc " + name,
                      {k: partial(timed, *args, "-o", d/"out.o", env=e)
                       for k, e in allocs.items()}, rounds)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output")
    p.add_argument("--rounds", type=int, default=9)
    p.add_argument("--allocators", action="store_true")
    p.add_argument("--startup-only", action="store_true",
                   help="extended AArch64, static glibc and Clang launch comparison")
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        trials = list(language(d, args.rounds, args.startup_only))
        if not args.startup_only:
            trials.extend(linkers(d, args.rounds))
        save(args.output, trials)
        if args.allocators:
            trials.extend(allocators(d, args.rounds))
            save(args.output, trials)
