#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""An end-to-end Linux test with CMake, Ninja, the native launcher and real C++ compiles."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from routes import need


def ok(args, cwd, env):
    p = subprocess.run(args, cwd=cwd, env=env, capture_output=True, timeout=120)
    need(p.returncode == 0, (args[:3], p.returncode, p.stdout[-520:], p.stderr[-520:]))
    return p.stdout


def fixture(src):
    src.mkdir()
    (src/"CMakeLists.txt").write_text("""cmake_minimum_required(VERSION 3.22)
project(Example LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
add_executable(item main.cpp a.cpp b.cpp c.cpp d.cpp e.cpp f.cpp debug.cpp time.cpp)
target_include_directories(item PRIVATE early late)
set_source_files_properties(debug.cpp PROPERTIES COMPILE_OPTIONS "-g")
""")
    for n in ("early", "late"):
        (src/n).mkdir()
    (src/"late/config.h").write_text("#define CONFIG 3\n")
    (src/"shared.h").write_text("""#pragma once
#include <config.h>
#if __has_include("optional.h")
#include "optional.h"
#else
#define OPTIONAL 0
#endif
template<int N> struct Value { static constexpr int data = N + CONFIG + OPTIONAL; };
""")
    (src/"later.h").write_text("#pragma once\n#define EXTRA 10\n")
    for name in "abcdef":
        declaration = f"int {name}();\n"
        if name in "abc":
            (src/(name+".h")).write_text('#pragma once\n#include "shared.h"\n'+declaration)
            start = f'#include "{name}.h"\n#include "later.h"\n'
            expr = "Value<1>::data + EXTRA"
        else:
            start, expr = '#include "shared.h"\n', "Value<1>::data"
        (src/(name+".cpp")).write_text(start+f"int {name}() {{ return {expr}; }}\n")
    (src/"debug.cpp").write_text('#include "shared.h"\nint debug() {return 0;}\n')
    (src/"time.cpp").write_text('#include "shared.h"\nconst char *stamp() { return __TIME__; }\n')
    (src/"main.cpp").write_text('#include <cstdio>\n'+"".join(f"int {n}();\n" for n in "abcdef")+
                                'int main() { std::printf("%d\\n", a()+b()+c()+d()+e()+f()); }\n')


def fresh(src, folder, engine, env, tools):
    fixture(src)
    ok(["cmake", "-G", "Ninja", "-S", src, "-B", folder, "-DCMAKE_CXX_COMPILER=/usr/bin/ig++",
        "-DCMAKE_CXX_FLAGS=-O0 -g0", "-DCMAKE_CXX_COMPILER_LAUNCHER="+str(tools),
        "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON"], src, env)
    # Outside a session the very same launcher must preserve all arguments.
    need(ok([tools, "/bin/echo", "alpha", "two words", "--"], src, env) == b"alpha two words --\n", "passthrough")
    run = ["/usr/bin/python3", "-I", "-B", str(engine/"session.py")] if engine else ["igcc-lab", "build"]
    return run+[str(folder), "--target", "item", "--verbose", "-j", "2"]


def experiment(root, engine, tools):
    src = root/"src"
    folder = root/"build"
    env = dict(PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME=str(root), IGCC_CACHE="0", IGCC_PIPE="0",
               CCACHE_DISABLE="1", SOURCE_DATE_EPOCH="1735689600")
    cmd = fresh(src, folder, engine, env, tools)
    report = root/"session.json"
    path = src/"a.cpp"
    original = path.read_text()
    log = root/"compile.log"
    with log.open("wb") as out, subprocess.Popen(
            [*cmd, "--interactive", "--check", "--report", report],
            cwd=root, stdin=subprocess.PIPE, stdout=out, stderr=subprocess.PIPE,
            env=env, start_new_session=True) as p:
        try:
            def step(answer=None, first=False):
                if not first:
                    p.stdin.write(b"\n")
                    p.stdin.flush()
                import select
                data = b""
                prompt = b"Enter to rebuild"
                while prompt not in data:
                    need(select.select([p.stderr.fileno()], [], [], 90)[0], "build timeout")
                    block = os.read(p.stderr.fileno(), 16384)
                    need(block, (data[-700:], log.read_bytes()[-800:]))
                    data += block
                sys.stdout.buffer.write(data)
                sys.stdout.flush()
                if answer is not None:
                    need(ok([folder/"item"], root, env) == f"{answer}\n".encode(), "stale executable")
                return data

            step(54, True)
            path.write_text(original.replace("Value<1>", "Value<6>"))
            step(59)
            path.write_text(original.replace("Value<1>", "Value<7>"))
            step(60)
            (src/"early/config.h").write_text("#define CONFIG 4\n")
            # Ninja cannot discover a newly present shadow by itself.
            # The edited main is the only dirty object in this build.
            path.write_text(original.replace("Value<1>", "Value<9>"))
            step(63)
            path.write_text(original+"#error user_diagnostic\n")
            step()
            path.write_text(original)
            step(55)
            step(55)
            p.stdin.write(b"q\n")
            p.stdin.flush()
            need(p.wait(timeout=15) == 0, "exit")
        finally:
            if p.poll() is None:
                p.kill()
    steps = json.loads(report.read_text())["steps"]
    need([v["status"] == 0 for v in steps] == [True]*4+[False, True, True], "error recovery")
    need(report.stat().st_mode & 0o777 == 0o600 and str(root) not in report.read_text(), "report privacy")
    need(b"user_diagnostic" in log.read_bytes() and b"igcc-resume:" not in log.read_bytes(), "lost diagnostics")
    need(not steps[0]["reused_plan"] and all(r["reused_plan"] for r in steps[1:]), "unnecessary replan")
    need(steps[0]["served"] == steps[0]["verified"] == 6 and steps[0]["results"].get("time macro") == 1,
         ("clean", steps[0]["results"]))
    for step in steps[1:3]:
        need(step["served"] == step["verified"] == 1 and step["events"][0]["body"], "body not resumed")
    need(steps[3]["results"].get("changed search") == 1 and steps[4]["direct"] == 1, "fallback paths")
    event, = steps[4]["events"]
    need(event["status"] != 0 and event["diagnostic_bytes"] > 0 and len(event["diagnostic_sha256"]) == 64,
         "missing error evidence")
    need(steps[6]["launched"] == 0 and steps[6]["candidates"] == 7, "unchanged rebuild")
    # This must work in a fresh process and without an igcc-lab session.
    path.write_text(original.replace("Value<1>", "Value<2>"))
    ok(["cmake", "--build", folder, "--parallel", "2"], root, env)
    need(ok([folder/"item"], root, env) == b"56\n", "unmanaged build")
    path.write_text(original)
    extra = root/"fast.json"
    ok([*cmd, "--report", extra], root, env)
    fast = json.loads(extra.read_text())["steps"][0]
    need(fast["served"] == 1 and fast["verified"] == 0 and ok([folder/"item"], root, env) == b"55\n",
         "normal execution")
    print("checked 7 interactive builds, unassisted and fast builds")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--engine", type=Path)
    cli.add_argument("--client", type=Path, default=Path("/usr/bin/igcc-lab-launch"))
    a = cli.parse_args()
    with TemporaryDirectory() as tmp:
        experiment(Path(tmp).resolve(), a.engine.resolve() if a.engine else None, a.client.resolve())
