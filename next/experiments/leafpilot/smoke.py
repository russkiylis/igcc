#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Differential native C++ driver, IDE diagnostics and CMake rebuild checks."""
from argparse import ArgumentParser
from contextlib import chdir
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from stage import ENV, SIDES, need, variant_of, verify

DIALECTS = tuple(prefix + year for prefix in ("c++", "gnu++")
                 for year in ("98", "03", "11", "14", "17", "20", "23", "26"))
MODES = (("-O0", "-g"), ("-O2",), ("-O2", "-g"))
PROGRAM = """template<class T> struct Storage {
  typedef T value;
  union { value cell; double wide; };
  struct Item { typedef value result; };
  operator value() const { return cell; }
  friend value next(const Storage& x) { return x.cell + 1; }
};
struct Base { static int plus(int v) { return v + 1; } };
template<class B> struct Derived : B {
  using B::plus;
  static int call(int v) { return plus(v); }
};
#if __cplusplus >= 201103L
static_assert(sizeof(Storage<int>::Item::result) == sizeof(int), "bad alias");
#endif
#if __cplusplus >= 202002L
template<class T> concept Readable = requires(T t) { next(t); };
static_assert(Readable<Storage<int>>);
#endif
#if defined(__cpp_pack_indexing)
template<class... T> using Head = T...[0];
static_assert(sizeof(Head<int, double>) == sizeof(int));
#endif
int main() {
  Storage<int> x;
  x.cell = 40;
  Storage<int>::Item::result y = next(x);
  return Derived<Base>::call(y) != 42;
}
"""
ERROR = """struct Primary { int a int b; int next; };
#line 710 "continued.cc"
struct After { int recovered; long recovered; };
struct Clean { int v; int get() {return v;} };
"""
FIX = b'fix-it:"case.cc":{1:23-1:23}:";"\n'
PROJECT = {
    "CMakeLists.txt": """cmake_minimum_required(VERSION 3.20)
project(driver_smoke LANGUAGES CXX)
if(NOT CMAKE_CXX_COMPILER_ID STREQUAL "GNU" OR
   NOT CMAKE_CXX_COMPILER_VERSION VERSION_EQUAL "16.2.0" OR
   CMAKE_CXX_COMPILER_LAUNCHER)
  message(FATAL_ERROR "GCC detection failed")
endif()
find_package(Threads REQUIRED)
add_executable(app main.cpp api.cpp)
target_compile_features(app PRIVATE cxx_std_20)
target_compile_options(app PRIVATE -O2 -g -frandom-seed=leafpilot -Werror=date-time)
target_link_libraries(app PRIVATE Threads::Threads)
""",
    "api.hpp": """#pragma once
#include <memory>
struct Service {
  Service();
  ~Service();
  int read() const;
private:
  struct Impl;
  std::unique_ptr<Impl> impl;
};
""",
    "api.cpp": """#include "api.hpp"
#include "private.hpp"
struct Service::Impl {
  template<class T> struct Box { using value = T; };
  Box<int>::value read() const { return 40 + offset; }
};
Service::Service() : impl(std::make_unique<Impl>()) {}
Service::~Service() = default;
int Service::read() const { return impl->read(); }
""",
    "main.cpp": r'''#include "api.hpp"
#include <cstdio>
#include <thread>
int main() {
  Service svc;
  int result = 0;
  std::thread runner([&] { result = svc.read(); });
  runner.join();
  std::printf("%d\n", result);
}
''',
}


def run(cmd, *, invalid=False, stdout=b""):
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True,
                       env={**ENV, "TMPDIR": str(Path.cwd())}, timeout=120)
    need(p.returncode == int(invalid) and (stdout is None or p.stdout == stdout),
         "unexpected status or stdout")
    if invalid:
        need(p.stderr and b"internal compiler error" not in p.stderr.lower(), "bad diagnostic")
    else:
        need(not p.stderr, "unexpected diagnostics")
    return p.stderr


def products(paths):
    return tuple(sha256(Path(path).read_bytes()).hexdigest() for path in paths)


def valid(driver, dialect, mode):
    flags = ["-std=" + dialect, *mode, "-frandom-seed=leafpilot", "-pedantic-errors",
             "-Wall", "-Wextra", "-Werror", "-save-temps=obj", "-MD", "-MF", "unit.d",
             "-MT", "unit.o", "-c", '"input source.cc"', "-o", "unit.o"]
    Path("compile.rsp").write_text(" ".join(flags) + "\n")
    paths = ("unit.ii", "unit.s", "unit.o", "unit.d", "program")
    for path in paths:
        Path(path).unlink(missing_ok=True)
    run([driver, "@compile.rsp"])
    need(Path("unit.d").read_bytes().startswith(b"unit.o: input\\ source.cc"), "wrong dependencies")
    need(Path("unit.o").read_bytes().startswith(b"\x7fELF"), "missing object")
    run([driver, "unit.o", "-o", "program"])
    run(["./program"])
    return products(paths)


def sarif(raw):
    data = json.loads(raw)
    result, = data["runs"]
    invocation, = result["invocations"]
    need(invocation["executionSuccessful"] is False and not invocation["toolExecutionNotifications"],
         "unexpected SARIF invocation")
    # Driver path, generated argument list and timestamps are invocation metadata.
    for field in ("arguments", "startTimeUtc", "endTimeUtc"):
        del invocation[field]
    errors = [r for r in result["results"] if r["level"] == "error"]
    need(len(errors) >= 2, "SARIF missed parser recovery")
    fix = errors[0]["fixes"][0]["artifactChanges"][0]["replacements"][0]
    need(fix["insertedContent"]["text"] == ";" and fix["deletedRegion"] ==
         {"startLine": 1, "startColumn": 23, "endColumn": 23}, "incorrect SARIF repair")
    loc = errors[1]["locations"][0]["physicalLocation"]
    need(loc["artifactLocation"]["uri"] == "continued.cc" and loc["region"]["startLine"] == 710,
         "incorrect SARIF source location")
    return data


def invalid(driver, dialect):
    args = [driver, "-std=" + dialect, "-fsyntax-only", "-fdiagnostics-color=never"]
    plain = run([*args, "-fdiagnostics-parseable-fixits", "case.cc"], invalid=True)
    need(FIX in plain and b"continued.cc:710:" in plain, "incorrect fix-it or recovery")
    structured = run([*args, "-fdiagnostics-format=sarif-stderr", "case.cc"], invalid=True)
    return plain, sarif(structured)


def project(driver):
    tree = Path("build")
    src = Path("src")
    header = src / "private.hpp"
    header.write_text("constexpr int offset = 1;\n")
    run(["cmake", "-G", "Ninja", "-S", src, "-B", tree, "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
         "-DCMAKE_CXX_COMPILER=" + str(driver)], stdout=None)
    commands = json.loads((tree / "compile_commands.json").read_bytes())
    need(len(commands) == 2 and all(r["command"].startswith(str(driver) + " ") for r in commands),
         "CMake selected a different driver")
    ninja = ["ninja", "-C", tree, "-d", "keepdepfile", "-j", "2", "--quiet", "app"]
    app = tree / "app"
    obj = tree / "CMakeFiles/app.dir"
    main, impl = obj / "main.cpp.o", obj / "api.cpp.o"
    outputs = (app, main, impl, obj / "main.cpp.o.d", obj / "api.cpp.o.d")
    run(ninja)
    run([app], stdout=b"41\n")
    before = products(outputs)
    stamps = {p: p.stat().st_mtime_ns for p in outputs}
    header.write_text("constexpr int offset = 2;\n")
    run(ninja)
    run([app], stdout=b"42\n")
    after = products(outputs)
    need(before[0] != after[0] and before[2] != after[2] and before[1] == after[1]
         and before[3:] == after[3:] and stamps[main] == main.stat().st_mtime_ns,
         "bad dependency rebuild")
    stable = {p: p.stat().st_mtime_ns for p in outputs}
    run(ninja, stdout=None)
    need(stable == {p: p.stat().st_mtime_ns for p in outputs}, "nonempty no-op")
    shutil.rmtree(tree)
    return before, after


def check(drivers):
    Path("input source.cc").write_text(PROGRAM)
    Path("case.cc").write_text(ERROR)
    src = Path("src")
    src.mkdir()
    for name, data in PROJECT.items():
        (src / name).write_text(data)
    for i, dialect in enumerate(DIALECTS):
        for n, mode in enumerate(MODES):
            commands = [d if (i+n) % 2 else d.with_name("g++") for d in drivers]
            lhs, rhs = (valid(d, dialect, mode) for d in commands)
            need(lhs == rhs, "different preprocess, assembly, object, depfile or executable")
        lhs, rhs = (invalid(d, dialect) for d in drivers)
        need(lhs == rhs, "different IDE diagnostics")
    for alias in ("g++", "ig++"):
        lhs, rhs = (project(d.with_name(alias)) for d in drivers)
        need(lhs == rhs, "different CMake outputs")
    return dict(dialects=len(DIALECTS), linked_cases=len(DIALECTS)*len(MODES),
                diagnostic_cases=len(DIALECTS)*2, cmake_cases=2)


def main(kit, output):
    os.umask(0o077)
    kit = kit.resolve(strict=True)
    drivers, hashes = verify(kit)
    need(not output.resolve().is_relative_to(kit), "choose a separate output directory")
    output.mkdir()
    with TemporaryDirectory(dir=output) as tmp, chdir(tmp):
        report = check([drivers[side] for side in SIDES])
    need(verify(kit)[1] == hashes, "changed compiler")
    print(json.dumps(report))
    with (output / "result.json").open("x") as stream:
        json.dump(dict(report, schema=1, variant=variant_of(hashes), compilers=hashes), stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("kit", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    try:
        main(args.kit, args.output)
    except Exception as error:
        tb = error.__traceback__
        while tb:
            print(Path(tb.tb_frame.f_code.co_filename).name, tb.tb_lineno, end=" ", file=sys.stderr)
            tb = tb.tb_next
        print(type(error).__name__, file=sys.stderr)
        raise SystemExit(1) from None
