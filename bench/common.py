"""Small wall-clock harness. One warm-up and shuffled, balanced measurements."""
import json
import os
from pathlib import Path
import platform
import random
import statistics
import subprocess as sp
import time

ENV = {k: v for k, v in os.environ.items()
       if not k.startswith(("IGCC_", "CCACHE_", "CMAKE_", "GCC_EXEC_PREFIX",
                            "COMPILER_PATH", "LD_PRELOAD", "CFLAGS", "CXXFLAGS", "LDFLAGS"))}
ENV.update(LC_ALL="C", PATH="/usr/bin:/bin", CCACHE_CONFIGPATH="/dev/null")
ROOT = Path(__file__).resolve().parent
UPSTREAM = Path(os.getenv("UPSTREAM", "/var/tmp/igcc/upstream"))


def run(*args, env=None, cwd=None, read=False):
    p = sp.run(args, env=ENV | (env or {}), cwd=cwd, text=True,
               stdout=sp.PIPE if read else sp.DEVNULL, stderr=sp.PIPE)
    if p.returncode:
        diagnostic = (p.stdout or "")[-2500:] + p.stderr[-3000:]
        raise RuntimeError(f"{args[:10]} -> {p.returncode}\n{diagnostic}")
    return p.stdout.strip() if read else None


def source(prefix):
    matches = [p for p in UPSTREAM.glob(prefix + "-*") if p.is_dir()]
    if len(matches) != 1:
        raise ValueError(f"Need one {prefix} source tree in {UPSTREAM}, got {matches}")
    return matches[0]


def timed(*args, **kw):
    t = time.perf_counter_ns()
    run(*args, **kw)
    return (time.perf_counter_ns() - t) / 1e6


def measure(name, cases, rounds=7, warmup=True):
    names = list(cases)
    order = names.copy()
    rng = random.Random(42)
    samples = {k: [] for k in names}
    schedule = []
    if warmup:
        for k in names:
            cases[k]()
    for i in range(rounds):
        if i % 2 == 0:
            rng.shuffle(order)
        else:
            order.reverse()
        schedule.append(order.copy())
        for k in order:
            samples[k].append(round(cases[k](), 5))
    medians = {k: round(statistics.median(v), 4) for k, v in samples.items()}
    ratios = {k: round(medians[names[0]]/v, 4) for k, v in medians.items()}
    print(name, "ms", medians, "speedup", ratios, flush=True)
    return dict(name=name, rounds=rounds, warmup=warmup, order=schedule,
                ms=samples, median_ms=medians, speedup=ratios)


def save(dest, trials, **extra):
    versions = {}
    for cc in ("gcc", "g++", "ccache", "mold", "ld.bfd", "ld.lld", "ld.gold", "cmake", "ninja"):
        if Path("/usr/bin", cc).exists():
            versions[cc] = run(cc, "--version", read=True).splitlines()[0]
    build_info = Path("/usr/share/doc/igcc/build-info")
    if build_info.is_file():
        versions["installed_igcc"] = build_info.read_text().splitlines()
    doc = dict(time=time.strftime("%Y-%m-%d %H:%M:%S %z"), kernel=platform.release(),
               machine=platform.machine(), cpus=os.cpu_count(), versions=versions,
               trials=trials, **extra)
    Path(dest).write_text(json.dumps(doc, indent=2) + "\n")
