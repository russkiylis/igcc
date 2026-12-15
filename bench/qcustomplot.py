#!/usr/bin/env python3
"""Replay the real CMake command for one large Qt translation unit, without cache."""
import argparse
from functools import partial
import hashlib
import json
from pathlib import Path
import re
import shlex
import statistics
import subprocess as sp
import tempfile

from common import ENV, ROOT, measure, run, save, source, timed


def setup(out, config, target):
    src = source("qcustomplot")
    env = {"IGCC_CACHE": "0", "SOURCE_DATE_EPOCH": "1760000000", "CCACHE_DISABLE": "1"}
    out.mkdir()
    run("cmake", "-S", src, "-B", out, "-G", "Ninja", "-DUSE_QT_VERSION=5",
        "-DCMAKE_CXX_COMPILER=/usr/bin/ig++", "-DCMAKE_C_COMPILER=/usr/bin/igcc",
        "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON", "-DCMAKE_BUILD_TYPE="+config, env=env)
    run("cmake", "--build", out, "-j2", "--target", target, env=env, read=True)
    db = json.loads((out/"compile_commands.json").read_text())
    entry, = [x for x in db if Path(x["file"]).name == "qcustomplot.cpp"]
    command = shlex.split(entry["command"])
    if command[0] != "/usr/bin/ig++" or "-c" not in command:
        raise RuntimeError("expected CMake to select ig++")
    return src, env, Path(entry["directory"]), command


def debug_diagnostics(out):
    # Debian's project enables -Werror in Debug. Preserve upstream flags
    # and compare both compilers on the exact same command and paths.
    _, env, cwd, command = setup(out, "Debug", "QCustomPlot_autogen")
    results = []
    for compiler in ("/usr/bin/g++", "/usr/bin/ig++"):
        call = sp.run([compiler, *command[1:]], cwd=cwd, env=ENV | env,
                      capture_output=True, timeout=300)
        results.append((call.returncode, call.stdout, call.stderr))
    code, stdout, stderr = results[0]
    if (results[0] != results[1] or code not in (0, 1)
            or (code == 1 and b"-Werror=" not in stderr) or b"internal compiler error" in stderr):
        raise RuntimeError("different or unexpected QCustomPlot Debug diagnostics")
    return dict(returncode=code, stdout_bytes=len(stdout), stderr_bytes=len(stderr),
                stderr_sha256=hashlib.sha256(stderr).hexdigest(),
                errors=re.findall(r"\[(-Werror=[^\]]+)\]", stderr.decode(errors="replace")))


def probe(out, config, rounds):
    src, env, cwd, command = setup(out, config, "QCustomPlot")
    obj = cwd / command[command.index("-o")+1]
    if not obj.is_file():
        raise RuntimeError("no object produced by the Qt build")
    # Use the distribution compiler for the consumer of the rebuilt library.
    cflags = shlex.split(run("pkg-config", "--cflags", "--libs", "Qt5Widgets",
                              "Qt5PrintSupport", read=True))
    run("/usr/bin/g++", "-std=c++17", "-fPIC", "-I"+str(src),
        ROOT.parent/"tests/qcustomplot.cpp", "-L"+str(out), "-lQCustomPlot",
        *cflags, "-o", out/"client")
    run(out/"client", env={"QT_QPA_PLATFORM": "offscreen", "LD_LIBRARY_PATH": str(out),
                           "XDG_RUNTIME_DIR": str(out.parent)})
    variants = {"GCC": "/usr/bin/g++", "igcc": "/usr/bin/ig++"}
    rss = {k: [] for k in variants}
    hashes = {k: set() for k in variants}

    def compile_one(label):
        obj.unlink(missing_ok=True)
        t = timed("/usr/bin/time", "-o", out/"rss", "-f", "%M",
                  variants[label], *command[1:], env=env, cwd=cwd)
        rss[label].append(int((out/"rss").read_text()))
        hashes[label].add(hashlib.sha256(obj.read_bytes()).hexdigest())
        return t

    row = measure("QCustomPlot " + config, {k: partial(compile_one, k) for k in variants}, rounds)
    row.update(median_peak_kib={k: statistics.median(v[1:]) for k, v in rss.items()},
               sha256={k: sorted(v) for k, v in hashes.items()},
               flags=[s.replace(str(out), "$BUILD").replace(str(src), "$SRC") for s in command[1:]],
               sources=src.name, qt=run("pkg-config", "--modversion", "Qt5Widgets", read=True),
               lines=len((src/"qcustomplot.cpp").read_bytes().splitlines()),
               client="stock g++ and Qt offscreen")
    return row


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output")
    p.add_argument("--rounds", type=int, default=5)
    p.add_argument("--config", nargs="+", default=["RelWithDebInfo"],
                   choices=["Debug", "Release", "RelWithDebInfo"])
    p.add_argument("--check-debug", action="store_true")
    args = p.parse_args()
    results = []
    with tempfile.TemporaryDirectory(dir="/var/tmp") as d:
        debug = debug_diagnostics(Path(d)/"check-debug") if args.check_debug else None
        for config in args.config:
            result = probe(Path(d)/config, config, args.rounds)
            results.append(result)
            save(args.output, results, debug_diagnostics=debug)
            if len({h for v in result["sha256"].values() for h in v}) != 1:
                raise RuntimeError(f"{config}: object mismatch")
