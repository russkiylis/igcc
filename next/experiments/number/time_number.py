#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Paired timings for two private cc1plus binaries, without a linker on the target."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
from statistics import median
import subprocess
from time import monotonic_ns

QT = {"state": "commands/changestatecommand.cpp", "image": "container/imagecontainer.cpp",
      "instance": "container/instancecontainer.cpp"}
TASKS = ("numbers", "types", *QT)


def synthetic(kind):
    if kind == "types":
        header = "template<class...> struct Seq {};\n"
        def arg(i, j):
            return ("int", "void", "char", "short", "float", "long")[(i+j) % 6]
    elif kind == "numbers":
        header = "template<unsigned...> struct Seq {};\n"
        def arg(i, j):
            return str(((i % 31)*97 + j*7) % 1021)
    else:
        raise ValueError(kind)
    body = "".join(f"using A{i}=Seq<" + ",".join(arg(i, j) for j in range(96)) + ">;\n"
                   for i in range(1500))
    return (header + body + "int check() {return sizeof(A0)+sizeof(A357);}\n").encode()


def flags(sysroot, source):
    triple = "x86_64-linux-gnu"
    base = sysroot/"usr/include"
    gcc = sysroot/"usr/lib/igcc/toolchains/16/lib/gcc"/triple/"16/include"
    std, qt = gcc/"c++", base/triple/"qt6"
    inc = [std, std/triple, std/"backward", gcc, base/triple, base, qt, qt/"QtCore", qt/"QtGui",
           qt/"QtCore/6.8.2", qt/"QtCore/6.8.2/QtCore"]
    if not all(p.is_dir() for p in inc):
        raise ValueError("need the complete x86-64 Linux C++, Qt and QtCore private headers")
    return ["-quiet", "-nostdinc", "-D_GNU_SOURCE", "-std=gnu++20", "-O2", "-g0", "-fPIC",
            "-frandom-seed=number", "-Wno-attributes", "-DQT_GUI_LIB", "-DQT_CORE_LIB",
            "-fdiagnostics-color=never", *("-isystem" + str(p) for p in inc),
            *("-I" + str(source/p) for p in ("commands", "container", "types", "interfaces"))]


def cpu():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((r.ru_utime + r.ru_stime)*1e9)


def run(image, opts, path, root):
    assembly, deps = root/"probe.s", root/"probe.d"
    for p in assembly, deps:
        p.unlink(missing_ok=True)
    command = [image, *opts, "-MD", deps, "-MT", "probe.o", path, "-o", assembly]
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000", TMPDIR=str(root/"tmp"))
    start_cpu, begin = cpu(), monotonic_ns()
    child = subprocess.run(command, cwd=root, env=env, capture_output=True, timeout=180)
    timing = [monotonic_ns() - begin, cpu() - start_cpu]
    if child.returncode or child.stdout or assembly.stat().st_size <= 80:
        raise ValueError((child.returncode, child.stderr[:400]))
    return timing, [sha256(x).hexdigest() for x in (assembly.read_bytes(), deps.read_bytes(), child.stderr)]


def summarize(rows):
    result = {}
    for j, name in enumerate(("wall", "cpu")):
        ratios = [r["number"][j]/r["base"][j] for r in rows]
        result[name] = dict(median_ratio=median(ratios), wins=sum(r < 1 for r in ratios),
                            pairs=len(rows), minimum=min(ratios), maximum=max(ratios))
    return result


def main():
    cli = ArgumentParser(description=__doc__)
    for key in ("control", "trial", "sysroot", "source", "work"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--rounds", type=int, default=12)
    cli.add_argument("--reverse", action="store_true")
    args = cli.parse_args()
    if args.rounds not in range(2, 65, 2):
        cli.error("use an even number of rounds from 2 to 64")
    root, source = args.work.resolve(), args.source.resolve()
    opts = flags(args.sysroot.resolve(), source)
    images = dict(base=args.control.resolve(strict=True), number=args.trial.resolve(strict=True))
    data = dict(images={k: sha256(v.read_bytes()).hexdigest() for k,v in images.items()}, cases={})
    if len(set(data["images"].values())) != 2 or root.is_relative_to(source):
        cli.error("need distinct compilers and a fresh work directory outside the Qt source")
    root.mkdir(mode=0o700)
    (root/"tmp").mkdir(mode=0o700)
    for name in TASKS[::-1] if args.reverse else TASKS:
        if name in QT:
            path = source/QT[name]
        else:
            path = root/(name + ".cc")
            path.write_bytes(synthetic(name))
        rows, expected = [], None
        for i in range(-1, args.rounds):
            row = {}
            for side in list(images)[::1 if i % 2 == 0 else -1]:
                timing, product = run(images[side], opts, path, root)
                if expected is None:
                    expected = product
                if product != expected:
                    raise ValueError(("different assembly, dependencies or diagnostics", name, side, i))
                row[side] = timing
            if i >= 0:
                rows.append(row)
        data["cases"][name] = dict(input=sha256(path.read_bytes()).hexdigest(), products=expected, rows=rows)
        print(name, summarize(rows), flush=True)
    with (root/"report.json").open("x") as f:
        json.dump(data, f, indent=2)


if __name__ == "__main__":
    main()
