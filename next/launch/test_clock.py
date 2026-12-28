#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify all three time builtins on both sides of the shared include boundary."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
NAMES = ("__DATE__", "__TIME__", "__TIMESTAMP__")
DAY = 1735689600


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(blob):
    return sha256(blob).hexdigest()


def run(root, epoch, *args):
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", TZ="UTC0", HOME=str(root), SOURCE_DATE_EPOCH=str(epoch),
               IGCC_CACHE="0", IGCC_PIPE="0", CCACHE_DISABLE="1")
    p = subprocess.run(args, cwd=root, env=env, capture_output=True, timeout=120)
    need(not p.returncode, (p.returncode, p.stdout[-450:], p.stderr[-450:]))
    return p.stdout


def fixture(src):
    src.mkdir()
    (src/"common.h").write_text("#pragma once\nstruct Example { int value; };\n")
    files, funcs = [], []
    for index, name in enumerate(NAMES):
        header = f"stamp{index}.h"
        (src/header).write_text(f'#include "common.h"\nstatic const char time_value[] = {name};\n')
        for suffix in "abc":
            key = f"prefix{index}{suffix}"
            (src/(key+".cpp")).write_text(f'#include "{header}"\nconst char *{key}() {{ return time_value; }}\n')
            files.append(key+".cpp")
            funcs.append(key)
        for token, expr in (("body", name), ("valid", '"ok"')):
            key = token+str(index)
            (src/(key+".cpp")).write_text(f'#include "common.h"\nconst char *{key}() {{ return {expr}; }}\n')
            files.append(key+".cpp")
            funcs.append(key)
    declarations = "".join(f"const char *{k}();\n" for k in funcs)
    calls = "".join(f"puts({k}());\n" for k in funcs)
    (src/"main.cpp").write_text('#include <cstdio>\n'+declarations+"int main() {\n"+calls+"}\n")
    (src/"CMakeLists.txt").write_text("cmake_minimum_required(VERSION 3.22)\nproject(Clock LANGUAGES CXX)\n"
                                     "add_executable(clocktest main.cpp "+" ".join(files)+")\n")
    for p in src.iterdir():
        os.utime(p, (DAY, DAY))


def observe(root, folder, epoch):
    output = run(root, epoch, folder/"clocktest")
    paths = sorted(folder.glob("CMakeFiles/clocktest.dir/*.cpp.o"))
    return dict(lines=output.decode().splitlines(), binary=digest((folder/"clocktest").read_bytes()),
                objects={p.name:digest(p.read_bytes()) for p in paths})


def measure(root):
    src, folder = root/"src", root/"build"
    fixture(src)
    run(root, DAY, "cmake", "-G", "Ninja", "-B", folder, "-S", src, "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
        "-DCMAKE_CXX_COMPILER=/usr/bin/ig++", "-DCMAKE_CXX_FLAGS=-O0 -g0",
        "-DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-lab-launch")
    report = dict(format=1, script=digest(Path(__file__).read_bytes()), series=[])
    for epoch in (DAY, DAY+90061):
        run(root, epoch, "cmake", "--build", folder, "-j2", "--target", "clean")
        run(root, epoch, "cmake", "--build", folder, "-j2")
        direct = observe(root, folder, epoch)
        run(root, epoch, "cmake", "--build", folder, "-j2", "--target", "clean")
        path = root/f"{epoch}.json"
        run(root, epoch, "igcc-lab", "build", folder, "-j2", "--check", "--report", path)
        trial = observe(root, folder, epoch)
        need(trial == direct, "different time product")
        report["series"].append(dict(epoch=epoch, direct=direct, trial=trial, report=json.loads(path.read_text())))
    return report


def check(doc):
    need(doc["format"] == 1 and doc["script"] == digest(Path(__file__).read_bytes())
         and [v["epoch"] for v in doc["series"]] == [DAY, DAY+90061], "time setup")
    for i, test in enumerate(doc["series"]):
        item = test["trial"]
        need(item == test["direct"] and len(item["objects"]) == 16, "clock outputs")
        date, clock = (("Jan  1 2025", "00:00:00"), ("Jan  2 2025", "01:01:01"))[i]
        expected = []
        for value in (date, clock, "Wed Jan  1 00:00:00 2025"):
            expected += [value]*4+["ok"]
        need(item["lines"] == expected, ("date or time disagreement", item["lines"]))
        step, = test["report"]["steps"]
        counts = Counter(e["result"] for e in step["events"])
        need(test["report"]["check"] and not step["status"] and step["served"] == step["verified"] == 3
             and step["launched"] == 16 and step["direct"] == 13 and counts["time macro"] == 3
             and counts["setup refused"] == 9 and counts["shared"] == 3, ("time routing", counts))
    need(doc["series"][0]["trial"]["binary"] != doc["series"][1]["trial"]["binary"], "stale timestamp")
    print("date, time and file stamp verified in headers and bodies at two distinct build epochs")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    with TemporaryDirectory() as d:
        data = measure(Path(d).resolve())
    with args.output.open("xb") as f:
        f.write(gzip.compress((json.dumps(data, sort_keys=True, indent=2)+"\n").encode(), mtime=0))
    check(data)
