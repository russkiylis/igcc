#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Change a header search, trigger a time macro, break and recover the selected source."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import focus
from focus import HERE, digest, need
import edits
from projects import CXX, LAUNCH, qml, query

HEADER = """#pragma once
#include <config.h>
#if __has_include("optional.h")
#include "optional.h"
#else
#define BONUS 0
#endif
template<int N> struct Value { static constexpr int answer = N+BASE+BONUS; };
"""


def execute(root):
    src, folder = root/"src", root/"build"
    early, late = src/"early", src/"late"
    early.mkdir(parents=True)
    late.mkdir()
    (late/"config.h").write_text("#define BASE 2\n")
    (src/"common.h").write_text(HEADER)
    (src/"CMakeLists.txt").write_text("""cmake_minimum_required(VERSION 3.22)
project(Single LANGUAGES CXX)
add_executable(probe main.cpp)
target_include_directories(probe PRIVATE early late)
""")
    path = src/"main.cpp"

    def save(n, prefix="", more=""):
        path.write_text(prefix+'#include <cstdio>\n#include "common.h"\n'
                        + f'int main() {{ std::printf("%d\\n",Value<{n}>::answer); }}\n'+more)

    save(1)
    query(root, "cmake", "-G", "Ninja", "-S", src, "-B", folder, "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
          "-DCMAKE_CXX_COMPILER="+str(CXX), "-DCMAKE_CXX_COMPILER_LAUNCHER="+str(LAUNCH),
          "-DCMAKE_CXX_FLAGS=-std=c++20 -O0 -g0")
    result = dict(format=1, side="checked", values=[], script=digest(Path(__file__).read_bytes()),
                  engine=qml.compiler(focus.ENGINE/"cxx"), client=digest(LAUNCH.read_bytes()))
    cmd = ["/usr/bin/python3", "-I", "-B", HERE/"focus.py", folder, "--file", path]
    with edits.builder(root, folder, "checked", result, interactive_command=cmd) as step:
        def check(value):
            step()
            if value is not None:
                need(query(folder, folder/"probe") == str(value)+"\n", "wrong program result")
            result["values"].append(value)

        check(3)
        save(2)
        check(4)
        # Ask Ninja to rebuild too. A new dependency may be invisible to an old .d file.
        (early/"config.h").write_text("#define BASE 5\n")
        save(3)
        check(8)
        save(4)
        check(9)
        (src/"optional.h").write_text("#define BONUS 20\n")
        save(5)
        check(30)
        save(6)
        check(31)
        save(7, prefix="// new banner\n")
        check(32)
        save(8, prefix="// new banner\n", more='const char *now() { return __TIME__; }\n')
        check(33)
        save(9, more="#error private_focus_failure\n")
        check(None)
        save(10)
        check(35)
        check(35)

    need(str(root) not in json.dumps(result) and "private_focus_failure" not in json.dumps(result),
         "private source or diagnostic in report")
    return result


def verify(doc):
    need(doc["format"] == 1 and doc["script"] == digest(Path(__file__).read_bytes()) and
         doc["values"] == [3, 4, 8, 9, 30, 31, 32, 33, None, 35, 35], "answers")
    rows = doc["report"]["steps"]
    expected = ("shared", "shared", "changed search", "shared", "changed search", "shared",
                "shared", "time macro", "diagnostic", "shared", "")
    need(len(rows) == len(expected) and doc["report"]["check"] and doc["report"]["mode"] == "focus", "steps")
    for i, (s, why) in enumerate(zip(rows, expected)):
        need(s["candidates"] == 1 and s["served"] == s["verified"] == int(why == "shared")
             and (s["status"] != 0) == (i == 8) and s["launched"] == int(bool(why))
             and s["results"] == ({why:1} if why else {}), (i, why, s["results"]))
    need(rows[1]["reused"] == 1 and rows[6]["reused"] == 0 and "setup_ns" in rows[6]["events"][0],
         "reused wrong source prefix")
    need(rows[8]["events"][0]["diagnostic_bytes"] > 0, "unrecorded error")
    print("11 builds, two changes in include search, time macro, syntax error, recovery and no-op verified")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        result = execute(Path(tmp).resolve())
    with args.output.open("xb") as f:
        f.write(gzip.compress((json.dumps(result, indent=2, sort_keys=True)+"\n").encode(), mtime=0))
    verify(result)
