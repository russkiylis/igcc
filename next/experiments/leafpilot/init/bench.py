#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure startup sharing in one laboratory cc1plus, compiling jobs in order."""
from argparse import ArgumentParser
from contextlib import chdir
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from smoke import ERROR, FIX, PROGRAM
from stage import ENV, digest, need

MODES = ("direct", "exec", "fork", "warm")
QT = ("commands/changestatecommand.cpp", "commands/createscenecommand.cpp",
      "container/instancecontainer.cpp", "commands/debugoutputcommand.cpp")
COMMON = ["-quiet", "-nostdinc", "-frandom-seed=pilot", "-fdiagnostics-color=never"]


def qt_options(source, sysroot, private):
    triple = "x86_64-linux-gnu"
    inc = sysroot / "usr/include"
    gcc = sysroot / "usr/lib/igcc/toolchains/16/lib/gcc" / triple / "16/include"
    std = gcc / "c++"
    qt = inc / triple / "qt6"
    extra = (private or sysroot) / "usr/include" / triple / "qt6/QtCore/6.8.2"
    includes = (std, std / triple, std / "backward", gcc, inc / triple, inc,
                qt, qt / "QtCore", qt / "QtGui", extra, extra / "QtCore")
    need(all(d.is_dir() for d in includes), "incomplete Qt or GCC headers")
    return (["-D_GNU_SOURCE", "-DQT_GUI_LIB", "-DQT_CORE_LIB", "-fPIC", "-Wno-attributes"]
            + ["-I" + str(source / d) for d in ("commands", "interfaces", "container", "types")]
            + ["-isystem" + str(d) for d in includes])


def commands(a):
    options = [*COMMON, "-std=gnu++20", "-O" + a.opt]
    if a.opt == "0":
        options.append("-g")
    if a.qt:
        options += qt_options(a.qt, a.sysroot, a.private)
    for i in range(len(QT) if a.qt else a.units):
        if a.qt:
            path = a.qt / QT[i]
        else:
            path = Path(f"unit{i:03}.cc")
            text = PROGRAM.replace("int main()", f"int run{i}()").replace("= 40;", f"= {i+2};")
            path.write_text(text)
        yield [*options, "-MD", f"unit{i}.d", "-MT", f"obj{i}.o", str(path), "-o", f"unit{i}.s"]


def cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((usage.ru_utime + usage.ru_stime) * 1e9)


def invoke(image, jobs, mode):
    env = dict(ENV, TMPDIR=str(Path.cwd()))

    def start(args):
        return subprocess.run([image, *args], stdin=subprocess.DEVNULL, capture_output=True,
                              env=env, timeout=300)

    if mode == "direct":
        children = [start(cmd) for cmd in jobs]
        need(all(not p.stdout for p in children), "unexpected compiler stdout")
        return [p.returncode for p in children], b"".join(p.stderr for p in children)
    args = ["--igcc-pilot-batch", mode]
    for i, cmd in enumerate(jobs):
        if i:
            args.append("--igcc-next")
        args.extend(cmd)
    p = start(args)
    lines = p.stdout.splitlines(keepends=True)
    need(len(lines) == len(jobs) and all(line in (b"igcc-status 0\n", b"igcc-status 1\n")
                                        for line in lines), "invalid per-job exit record")
    status = [int(line.split()[1]) for line in lines]
    need(p.returncode == max(status), "wrong batch status")
    return status, p.stderr


def measure(a, jobs):
    artifacts = [Path(f"unit{i}.{ext}") for i in range(len(jobs)) for ext in ("s", "d")]
    first = None
    pairs = []
    for i in range(-1, a.rounds):
        row = {}
        order = [MODES[(i + offset) % 4] for offset in (0, 1, 3, 2)]
        for mode in order:
            for path in artifacts:
                path.unlink(missing_ok=True)
            before = cpu()
            start = monotonic_ns()
            status, diagnostics = invoke(a.image, jobs, mode)
            elapsed = monotonic_ns() - start
            used = cpu() - before
            need(not any(status) and not diagnostics, "compilation failed or emitted diagnostics")
            current = [digest(path) for path in artifacts]
            if first is None:
                first = current
            need(current == first, "different assembly or dependencies")
            row[mode] = [elapsed, used]
        if i >= 0:
            pairs.append(row)
    ratios = {ref: median(r[ref][0] / r["warm"][0] for r in pairs) for ref in MODES[:-1]}
    return dict(rounds=pairs, units=len(jobs), workload="qt" if a.qt else "small",
                opt=a.opt, median_wall_over_warm=ratios,
                outputs=sha256("".join(first).encode()).hexdigest())


def diagnostics(image):
    Path("bad.cc").write_text(ERROR)
    Path("isolated.cc").write_text("#ifdef LEAK\n#error leaked definition\n#endif\nint next;\n")
    Path("original.cc").write_text(PROGRAM)
    Path("args.rsp").write_text("-std=gnu++26 -fsyntax-only isolated.cc\n")
    jobs = [[*COMMON, "-std=c++20", "-DLEAK=1", "-fsyntax-only", "original.cc"],
            [*COMMON, "-std=c++98", "-fdiagnostics-parseable-fixits", "-fsyntax-only", "bad.cc"],
            [*COMMON, "@args.rsp"]]
    control = invoke(image, jobs, "direct")
    need(control[0] == [0, 1, 0] and FIX.replace(b"case.cc", b"bad.cc") in control[1]
         and b"continued.cc:710:" in control[1], "expected rejection and recovery")
    structured = [[*COMMON, "-std=c++23", "-fsyntax-only",
                   "-fdiagnostics-format=sarif-stderr", "bad.cc"]]
    baseline = None
    for mode in MODES:
        if mode != "direct":
            need(invoke(image, jobs, mode) == control, "different diagnostics or macro leakage")
        status, diagnostic = invoke(image, structured, mode)
        need(status == [1], "expected structured rejection")
        result = json.loads(diagnostic)
        invocation, = result["runs"][0]["invocations"]
        for key in ("startTimeUtc", "endTimeUtc"):
            del invocation[key]
        if baseline is None:
            baseline = result
        need(result == baseline, "different SARIF arguments, fixes or locations")


def main(a):
    os.umask(0o077)
    for key in ("image", "qt", "sysroot", "private"):
        value = getattr(a, key)
        if value:
            setattr(a, key, value.resolve(strict=True))
    signature = digest(a.image)
    need(not a.out.exists(), "new output required")
    with TemporaryDirectory(dir=a.out.parent) as temp, chdir(temp):
        result = measure(a, list(commands(a)))
        diagnostics(a.image)
    need(digest(a.image) == signature, "changed binary")
    result.update(compiler=signature, schema=1, diagnostics=True)
    with a.out.open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(json.dumps(result["median_wall_over_warm"]))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("image", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--rounds", type=int, choices=(4, 8, 12, 16, 24), default=12)
    cli.add_argument("--opt", choices=("0", "2"), default="0")
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--units", type=int, choices=(2, 8, 24, 64), default=24)
    group.add_argument("--qt", type=Path)
    cli.add_argument("--sysroot", type=Path, default=Path("/"))
    cli.add_argument("--private", type=Path)
    main(cli.parse_args())
