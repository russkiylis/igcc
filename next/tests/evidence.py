#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check archived measurements against the exact packaged driver and front ends."""
from argparse import ArgumentParser
import json
from pathlib import Path
import re
import subprocess
import sys


def require(condition, what):
    if not condition:
        raise ValueError(what)


def load(path):
    return json.loads(path.read_text())


def programs(info):
    lines = info.read_text().splitlines()
    require(lines[0] in ("igcc 0.5.0~exp1", "igcc 0.5.0~exp2") and lines[1] == "GNU GCC 16.2.0" and
            lines[2] in ("target x86_64-linux-gnu", "target aarch64-linux-gnu")
            and lines[3] == "frontends native bolt", "unexpected package")
    rows = [line.split("  ") for line in lines if re.fullmatch("[0-9a-f]{64}  [^ ]+", line)]
    ids = {key: value for value, key in rows}
    require(len(rows) == len(ids) and {"cc1", "cc1plus", "lto1", "specs", "igcc"} <= ids.keys(),
            "incomplete compiler identification")
    return ids


def verify_diff(folder, ids, count):
    result = load(folder/"diff.json")
    require(result["seed"] == 14020 and re.fullmatch("[a-f0-9]{64}", result["cases_sha256"])
            and result["candidate"] == "installed" and result["groups"] ==
            [["gcc", "gnu89", "gcc.c-torture/execute/*.c"], ["g++", "gnu++20", "g++.dg/**/*.C"]],
            "workload changed")
    require(result["differences"] == result["upstream_crashes"] == result["assembler_temp_names"] == [],
            "inspect differences or crashes before archiving")
    require(set(result["results"]) == {"gcc", "g++"}, "language")
    edges = load(folder/"edges.json")
    for driver, frontend, report in (("gcc", "cc1", "c"), ("g++", "cc1plus", "cpp")):
        row = result["results"][driver]
        require(set(row) == {"same_object", "same_rejection"} and
                all(type(n) is int and n > 0 for n in row.values()) and sum(row.values()) == count,
                (driver, "incomplete sample"))
        check = load(folder/(report+".json"))
        front = result["frontends"][frontend]
        require(front["trial"] == ids[frontend] == check["frontend"] == edges["candidate"][frontend] and
                front["reference"] == check["reference"] == edges["reference"][frontend] != front["trial"],
                (driver, "different binaries"))
        print(driver, row)


def verify(folder, count, timings, qt, suites):
    info = folder/"build-info"
    ids = programs(info)
    if count:
        require(set(load(folder/"cmake.json")["versions"]) == {"13", "14", "15", "16"}, "GCC coverage")
        for script, name in (("compat", "cmake"), ("standards", "cpp"), ("cdialects", "c"), ("edges", "edges")):
            subprocess.run([sys.executable, "-B", Path(__file__).with_name(script+".py"),
                            folder/(name+".json"), "--info", info], check=True)
        verify_diff(folder, ids, count)
    for path in suites:
        subprocess.run([sys.executable, "-B", Path(__file__).with_name("upstream.py"), path, "--info", info],
                       check=True)
    for path in timings:
        doc = load(path)
        name, = [k for k in doc["modes"] if k in ("igcc16", "native16")]
        row = doc["modes"][name]["identity"]
        require(row["driver_sha256"] == ids["igcc"] and row["program_sha256"] == ids["cc1plus"],
                (path, "different timed compiler"))
        subprocess.run([sys.executable, "-B", Path(__file__).parents[1]/"tools/compare.py", path], check=True)
    for path in qt:
        row = load(path)["package"]
        require(row["driver"] == "igcc" and row["cc"] == row["cxx"] == ids["igcc"] and
                all(row[k] == ids[k] for k in ("cc1", "cc1plus")), (path, "wrong Qt compiler"))
    print("verified", folder.name, ids["cc1plus"])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--count", type=int, default=1500, help="cases per language, 0 for timing-only reports")
    p.add_argument("--timing", nargs="+", type=Path, default=[])
    p.add_argument("--qt", nargs="+", type=Path, default=[])
    p.add_argument("--suites", nargs="+", type=Path, default=[])
    a = p.parse_args()
    require(a.count > 0 or a.timing or a.qt, "supply tests or timings")
    verify(a.folder, a.count, a.timing, a.qt, a.suites)
