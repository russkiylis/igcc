#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Test all GCC 16.2 C++ dialect spellings using real CMake, linking and the installed launcher."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from projects import CXX, LAUNCH, ROOT, digest, qml, require
sys.path.insert(0, str(ROOT.parent/"tests"))
from standards import CASES, DIALECTS, SOURCE_SHA, TEST, inputs

START = '#include "interface.hpp"\n'
EXTRA = """extern "C" int cc_number(void);
const char *locations[] = { __FILE__, __BASE_FILE__, __FILE_NAME__ };
enum { first = __COUNTER__, second = __COUNTER__ };
typedef char sequence_ok[second-first == 1 ? 1 : -1];
struct FromC { FromC() { if (cc_number() != 42) __builtin_abort(); } };
FromC linked_with_c;
"""


def setup(src):
    src.mkdir()
    (src/"fromc.c").write_text("int cc_number(void) { return 42; }\n")
    rules = ["cmake_minimum_required(VERSION 3.22)", "project(Dialects LANGUAGES C CXX)",
             "add_library(fromc STATIC fromc.c)"]
    for i, (flags, _, _) in enumerate(CASES.values()):
        name = f"case{i}"
        folder = src/name
        folder.mkdir()
        for k in ("interface.hpp", "library.cpp", "probe.cpp"):
            (folder/k).write_bytes((TEST/"standards"/k).read_bytes())
        for unit, text in (("main", '#include "probe.cpp"\n'), ("lib", '#include "library.cpp"\n'),
                           ("paths", EXTRA)):
            (folder/(unit+".cpp")).write_text(START+text)
        files = " ".join(name+"/"+k+".cpp" for k in ("main", "lib", "paths"))
        rules.append(f"add_executable({name} {files})")
        rules.append(f"target_link_libraries({name} PRIVATE fromc)")
        rules.append(f"target_compile_options({name} PRIVATE -O1 -g0 {' '.join(flags)})")
    (src/"CMakeLists.txt").write_text("\n".join(rules)+"\n")
    return {str(p.relative_to(src)): digest(p.read_bytes()) for p in sorted(src.rglob("*")) if p.is_file()}


def run(folder, *args):
    env = dict(qml.ENV, LC_ALL="C.UTF-8")
    p = subprocess.run(args, cwd=folder, env=env, capture_output=True, timeout=360)
    require(not p.returncode, (p.returncode, p.stdout[-650:], p.stderr[-480:]))
    return p.stdout


def collect(build):
    products = {}
    for i, (mode, (_, value, strict)) in enumerate(CASES.items()):
        exe = build/f"case{i}"
        result = run(build, exe)
        require(result == f"{value} {int(strict)} 42 igcc\n".encode(), (mode, result))
        objects = {}
        for unit in ("main", "lib", "paths"):
            out = f"CMakeFiles/case{i}.dir/case{i}/{unit}.cpp.o"
            lines = run(build, "ninja", "-t", "deps", out).splitlines()
            require(b"(VALID)" in lines[0] and len(lines) > 2 and b".gch" not in b"".join(lines), "dependencies")
            objects[unit] = dict(obj=digest((build/out).read_bytes()), deps=digest(b"\n".join(lines[1:])))
        products[mode] = dict(result=result.decode().strip(), binary=digest(exe.read_bytes()), objects=objects)
    return dict(c=digest((build/"CMakeFiles/fromc.dir/fromc.c.o").read_bytes()), cases=products)


def exercise(root, gcc):
    raw = (gcc/"gcc/c-family/c.opt").read_bytes()
    require(digest(raw) == SOURCE_SHA and set(re.findall(r"^std=(\S*\+\+\S+)$", raw.decode(), re.M)) ==
            set(DIALECTS), "unexpected GCC dialects")
    build, src = root/"build", root/"src"
    doc = dict(format=1, inputs=inputs(), fixture=setup(src), options=digest(raw),
               engine=qml.compiler(Path("/usr/lib/igcc-lab/cxx")), reference=qml.compiler(CXX),
               client=digest(LAUNCH.read_bytes()), script=digest(Path(__file__).read_bytes()))
    run(root, "cmake", "-S", src, "-B", build, "-G", "Ninja", "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
        "-DCMAKE_CXX_COMPILER="+str(CXX), "-DCMAKE_C_COMPILER=/usr/bin/igcc",
        "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON", "-DCMAKE_UNITY_BUILD=OFF", "-DCMAKE_BUILD_TYPE=")
    run(root, "cmake", "--build", build, "--parallel", "2")
    doc["products"] = collect(build)
    print(len(CASES), "direct C/C++ programs", flush=True)
    run(root, "cmake", "--build", build, "--parallel", "2", "--target", "clean")
    require(not list(build.glob("CMakeFiles/case*.dir/*/*.cpp.o")), "old C++ objects")
    run(root, "cmake", "-S", src, "-B", build, "-DCMAKE_CXX_COMPILER_LAUNCHER="+str(LAUNCH))
    report = root/"report.json"
    run(root, "igcc-lab", "build", build, "-j2", "--verbose", "--check", "--report", report)
    require(collect(build) == doc["products"], "changed executable, object or dependency")
    doc["report"] = json.loads(report.read_text())
    return doc


def check(doc):
    require(doc["format"] == 1 and doc["inputs"] == inputs() and doc["options"] == SOURCE_SHA
            and doc["script"] == digest(Path(__file__).read_bytes()), "test identity")
    with TemporaryDirectory() as name:
        require(doc["fixture"] == setup(Path(name)/"src"), "fixture drift")
    report = doc["report"]
    step, = report["steps"]
    # The alternate --std option is deliberately not recognized by the session.
    total = 3*len(CASES)
    expected = total-3
    require(report["check"] and report["jobs"] == 2 and not report["interactive"]
            and not step["status"] and step["launched"] == total and step["groups"] == len(CASES)-1
            and step["served"] == step["verified"] == step["candidates"] == expected
            and step["direct"] == 3 and step["reused"] > 0 and step["results"] == dict(shared=expected),
            ("dialect coverage", {k: v for k, v in step.items() if k != "events"}))
    cases = doc["products"]["cases"]
    require(set(cases) == set(CASES) and len(doc["products"]["c"]) == 64, "test set")
    checked = Counter()
    for name, (_, lang, strict) in CASES.items():
        row = cases[name]
        require(row["result"] == f"{lang} {int(strict)} 42 igcc" and len(row["binary"]) == 64
                and set(row["objects"]) == {"main", "lib", "paths"}
                and all(len(v[k]) == 64 for v in row["objects"].values() for k in ("obj", "deps")), name)
        if name != "long-option":
            checked.update(v["obj"] for v in row["objects"].values())
    require(Counter(v["object"] for v in step["events"]) == checked and
            all(v["mode"] == "literal" and v["check_ns"] > 0 and v["result"] == "shared"
                for v in step["events"]), "checked dialect results")
    print(len(DIALECTS), "-std spellings,", len(CASES), "C/C++ programs,", expected,
          "checked objects,", step["direct"], "direct")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("gcc", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    require(not args.output.exists(), "existing output")
    with TemporaryDirectory() as folder:
        data = exercise(Path(folder).resolve(), args.gcc)
    check(data)
    with args.output.open("xb") as f:
        f.write(gzip.compress((json.dumps(data, sort_keys=True, indent=2)+"\n").encode(), mtime=0))
