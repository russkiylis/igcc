#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fast screening before the Qt edit benchmarks. Change only cc1/cc1plus."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
from pathlib import Path
from random import Random
import re
from statistics import median
from subprocess import run
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[2]
NAMES = ("zlib", "ninja", "fmt", "qt", "eigen", "plot")


def sha(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def require(value, message):
    if not value:
        raise ValueError(message)


def source(folder, pattern):
    src, = [d for d in folder.glob(pattern+"-*") if d.is_dir()]
    return src


def inputs(upstream):
    qt = run(["pkg-config", "--cflags", "Qt5Widgets", "Qt5PrintSupport"], capture_output=True,
             text=True, check=True).stdout.split()
    plot = source(upstream, "qcustomplot")
    fmt = source(upstream, "fmtlib")
    return {
        "zlib": (source(upstream, "zlib")/"deflate.c", ["-std=gnu17", "-O2"]),
        "ninja": (source(upstream, "ninja-build")/"src/build.cc", ["-std=c++17", "-O2"]),
        "fmt": (fmt/"src/format.cc", ["-std=c++20", "-O0", "-g", "-I"+str(fmt/"include")]),
        "qt": (ROOT/"tests/qcustomplot.cpp", ["-std=c++20", "-O0", "-g", "-I"+str(plot), *qt]),
        "eigen": (ROOT/"bench/eigen.cpp", ["-std=c++20", "-O2", "-I/usr/include/eigen3"]),
        "plot": (plot/"qcustomplot.cpp", ["-std=c++20", "-fsyntax-only", "-DQCUSTOMPLOT_COMPILE_LIBRARY", *qt]),
    }


def measure(args, work):
    tools = {}
    env = dict(PATH="/usr/bin:/bin", HOME=str(work), LC_ALL="C", TMPDIR=str(work),
               SOURCE_DATE_EPOCH="1700000000", CCACHE_DISABLE="1", IGCC_CACHE="0", IGCC_PIPE="0")
    driver = args.root.resolve()/"bin"
    version = run([driver/"g++", "-dumpfullversion"], check=True, env=env, capture_output=True).stdout
    require(version == b"16.2.0\n", version)
    target = run([driver/"g++", "-dumpmachine"], check=True, env=env, capture_output=True).stdout
    cases = inputs(args.source.resolve())
    for value in args.compiler:
        name, path = value.split("=", 1)
        require(re.fullmatch("[a-z0-9-]+", name) and name not in tools, name)
        folder = work/name
        folder.mkdir()
        tools[name] = {}
        for compiler, exe in (("gcc", "cc1"), ("g++", "cc1plus")):
            item = (Path(path)/exe).resolve(strict=True)
            (folder/exe).symlink_to(item)
            selected = run([driver/compiler, "-B"+str(folder)+"/", "-print-prog-name="+exe],
                           check=True, env=env, capture_output=True, text=True).stdout.strip()
            require(Path(selected).samefile(item), "wrong frontend")
            tools[name][exe] = sha(item)
    data = dict(schema=1, version=version.decode().strip(), target=target.decode().strip(),
                tools=tools, rounds=args.rounds, cases={})
    rng = Random(42)
    obj = work/"sample.o"
    for key in args.cases:
        src, flags = cases[key]
        driver_name = "gcc" if key == "zlib" else "g++"
        fixed = ["-frandom-seed=screen", "-fPIC", *flags, "-c", str(src), "-o", str(obj)]
        records = data["cases"][key] = dict(source=sha(src), file=src.name,
            flags=[x.replace(str(args.source.resolve()), "$UPSTREAM") for x in flags], rows=[])
        for turn in range(args.rounds + 1):
            if not turn or turn % 2:
                order = list(tools)
                rng.shuffle(order)
            else:
                order.reverse()
            rows = []
            for name in order:
                obj.unlink(missing_ok=True)
                cmd = [driver/driver_name, "-B"+str(work/name)+"/", *fixed]
                start = perf_counter_ns()
                p = run(cmd, env=env, cwd=work, capture_output=True, timeout=300)
                duration = perf_counter_ns() - start
                require(p.returncode == 0 and (obj.is_file() == (key != "plot")),
                        (name, key, p.stderr[-1000:]))
                rows.append(dict(tool=name, ms=round(duration/1e6, 3),
                                 object=sha(obj) if obj.is_file() else None))
            if turn:
                records["rows"].append(rows)
            print(key, turn, *(f"{r['tool']}={r['ms']}" for r in rows), flush=True)
    return data


def check(data):
    names = list(data["tools"])
    n = data["rounds"]
    require(data["schema"] == 1 and data["version"] == "16.2.0" and n >= 2 and not n % 2 and
            len(names) >= 2 and data["cases"], "incomplete run")
    require(len(set(sha["cc1plus"] for sha in data["tools"].values())) == len(names),
            "duplicate frontends")
    print("median seconds", *names)
    times = {}
    for key, record in data["cases"].items():
        rows = record["rows"]
        require(key in NAMES and len(rows) == n, key)
        objects = set()
        for i, samples in enumerate(rows):
            order = [s["tool"] for s in samples]
            require(sorted(order) == sorted(names) and (i % 2 == 0 or
                    order == [s["tool"] for s in reversed(rows[i-1])]), "order")
            for s in samples:
                require(s["ms"] > 0 and ((key == "plot") == (s["object"] is None)), key)
                objects.add(s["object"])
        require(len(objects) == 1, (key, "output bytes differ"))
        times[key] = [median([s["ms"] for row in rows for s in row if s["tool"] == name])/1000
                      for name in names]
        print(key, *(round(x, 3) for x in times[key]))
    print("sum", *(round(sum(rows), 3) for rows in zip(*times.values())))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--root", type=Path, help="vanilla compiler prefix, omit for offline checks")
    p.add_argument("--compiler", nargs="+", metavar="NAME=/directory/with/cc1")
    p.add_argument("--source", type=Path, default=Path(os.getenv("UPSTREAM", "/work/upstream")))
    p.add_argument("--cases", nargs="+", choices=NAMES, default=NAMES)
    p.add_argument("--rounds", type=int, default=4)
    a = p.parse_args()
    if a.root:
        if a.output.exists() or not a.compiler or a.rounds < 2 or a.rounds % 2:
            p.error("specify distinct compilers, a new output and an even round count")
        with TemporaryDirectory(prefix="igcc-screen-") as tmp:
            result = measure(a, Path(tmp))
        with a.output.open("x") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
    check(json.loads(a.output.read_text()))
