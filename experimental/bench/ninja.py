#!/usr/bin/env python3
"""Compare complete Ninja builds at identical linker settings. No ccache or launchers."""
from argparse import ArgumentParser
from pathlib import Path
import random
import statistics
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bench"))
from common import run, save, source, timed  # noqa: E402

ENV = dict(IGCC_PIPE="0", IGCC_CACHE="0", IGCC_LD="system",
           CCACHE_DISABLE="1", SOURCE_DATE_EPOCH="1760000000")
TOOLS = {
    "GCC": ("gcc", "g++", 0),
    "igcc": ("igcc", "ig++", 0),
    "Clang": ("clang-19", "clang++-19", 0),
    "igcc unity": ("igcc", "ig++", 4),
    "Clang unity": ("clang-19", "clang++-19", 4),
}


def exercise(exe):
    if run(exe, "--version", read=True) != "1.12.1":
        raise ValueError("unexpected version")
    comment = run("readelf", "-p", ".comment", exe, read=True)
    if "mold " not in comment:
        raise ValueError("expected mold in link result")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "build.ninja").write_text(
            "rule copy\n  command = cp $in $out\nbuild a: copy input\nbuild end: copy a\n")
        (root / "input").write_text("first")
        run(exe, cwd=tmp)
        if (root / "end").read_text() != "first":
            raise RuntimeError("build output")
        if "no work to do" not in run(exe, cwd=tmp, read=True):
            raise RuntimeError("unexpected rebuild")
        (root / "input").write_text("second")
        (root / "a").unlink()
        run(exe, cwd=tmp)
        if (root / "end").read_text() != "second":
            raise RuntimeError("edit not propagated")


def trial(tmp, options):
    src = source("ninja-build")
    outs = {}
    for index, (key, (cc, cxx, batch)) in enumerate(TOOLS.items()):
        out = tmp / str(index)
        opts = ["-DCMAKE_UNITY_BUILD=" + ("ON" if batch else "OFF")]
        if batch:
            opts.append("-DCMAKE_UNITY_BUILD_BATCH_SIZE=" + str(batch))
        run("cmake", "-S", src, "-B", out, "-G", "Ninja", "-DBUILD_TESTING=OFF",
            "-DCMAKE_C_COMPILER=/usr/bin/" + cc, "-DCMAKE_CXX_COMPILER=/usr/bin/" + cxx,
            "-DCMAKE_BUILD_TYPE=" + options.config, "-DCMAKE_LINKER_TYPE=MOLD",
            "-DCMAKE_C_COMPILER_LAUNCHER=", "-DCMAKE_CXX_COMPILER_LAUNCHER=", *opts,
            env=ENV, read=True)
        compiler, = (out / "CMakeFiles").glob("*/CMakeCXXCompiler.cmake")
        data = compiler.read_text()
        kind = "Clang" if "Clang" in key else "GNU"
        if f'set(CMAKE_CXX_COMPILER_ID "{kind}")' not in data:
            raise ValueError("unexpected compiler")
        outs[key] = out
    samples = {key: [] for key in TOOLS}
    counts, sizes = {}, {}
    order = list(TOOLS)
    rng = random.Random(42)
    schedule = []
    # Save after every complete round. A partial round is never in the data.
    for i in range(-int(not options.no_warmup), options.rounds):
        if i >= 0:
            if i % 2 == 0:
                rng.shuffle(order)
            else:
                order.reverse()
            schedule.append(order.copy())
        for key in order:
            out = outs[key]
            run("ninja", "-C", out, "-t", "clean", env=ENV)
            # Ignore CMake's own compiler-ID probes, which are not target outputs.
            if (out / "ninja").exists() or list(out.glob("CMakeFiles/*.dir/**/*.o")):
                raise RuntimeError("unclean working directory")
            ms = timed("ninja", "-C", out, "-j", str(options.jobs), "ninja", env=ENV, read=True)
            exercise(out / "ninja")
            n = len(list(out.glob("CMakeFiles/*.dir/**/*.o")))
            if not n or counts.setdefault(key, n) != n:
                raise ValueError("inconsistent object count")
            sizes[key] = (out / "ninja").stat().st_size
            print(time.strftime("%H:%M:%S"), "warmup" if i < 0 else i + 1, key,
                  f"{ms / 1000:.3f} s", n, "objects", flush=True)
            if i >= 0:
                samples[key].append(round(ms, 5))
        if i < 0:
            continue
        med = {k: round(statistics.median(v), 4) for k, v in samples.items()}
        row = dict(name="Ninja · CMake + mold", rounds=i+1, warmup=not options.no_warmup, order=schedule, ms=samples,
                   median_ms=med, speedup={k: round(med["GCC"]/v, 4) for k, v in med.items()},
                   config=options.config, ninja_jobs=options.jobs, sources=src.name,
                   object_counts=counts, elf_bytes=sizes, tools=TOOLS, env=ENV,
                   checked=["mold", "GNU or Clang ID", "ninja 1.12.1", "copy", "no-op", "edit"])
        save(options.output, [row], clang=run("clang-19", "--version", read=True).splitlines()[0])
        print("Medians", med, flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("output")
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--no-warmup", action="store_true")
    p.add_argument("--gcc-pairs", action="store_true",
                   help="compare Debian and igcc with and without CMake unity batches")
    p.add_argument("-j", "--jobs", type=int, default=4)
    p.add_argument("--config", default="Debug", choices=["Debug", "Release", "RelWithDebInfo"])
    args = p.parse_args()
    if args.gcc_pairs:
        TOOLS = {"GCC": TOOLS["GCC"], "igcc": TOOLS["igcc"],
                 "GCC unity": ("gcc", "g++", 4), "igcc unity": TOOLS["igcc unity"]}
    with tempfile.TemporaryDirectory(prefix="ninja-alternatives-", dir="/var/tmp") as d:
        trial(Path(d), args)
