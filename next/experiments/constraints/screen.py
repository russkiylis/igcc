#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time uninstrumented variants before collecting mapping counts."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from statistics import median
from subprocess import run
from tempfile import TemporaryDirectory
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
CASES = ("ranges", "mapped")
STEPS = ("control", "early")
ORDER = [list(STEPS[::s]) for s in (1, -1, -1, 1, 1, -1)]
EVENT = re.compile(rb"(?m)^igcc-map ([0-9]+(?: [0-9]+){4})\n")
FLAGS = ["-std=c++20", "-g0", "-O0", "-fconcepts-diagnostics-depth=3", "-c"]


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def sources():
    return {f: digest(HERE/f) for f in ("generate.py", "mapped.cc", "ranges.cc", "invalid.cc")}


def measure(build, scratch):
    require(os.geteuid() != 0, "run as a regular user")
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1735689600",
               IGCC_CACHE="0", CCACHE_DISABLE="1")
    commands, hashes = {}, {}
    for mode in (*STEPS, "count"):
        exe = build/mode/"cxx"
        commands[mode] = exe
        cc = run([exe, "-print-prog-name=cc1plus"], capture_output=True, text=True, env=env, check=True)
        program = Path(cc.stdout.strip())
        require(program.samefile(exe.with_name("cc1plus")), "different front end")
        hashes[mode] = digest(program)
    for case in (*CASES, "invalid"):
        path = HERE/(case+".cc")
        (scratch/path.name).write_bytes(path.read_bytes())

    def compile_one(case, mode, std="c++20"):
        obj = scratch/"test.o"
        start = perf_counter_ns()
        proc = run([commands[mode], "-std="+std, *FLAGS[1:], case+".cc", "-o", obj.name],
                   cwd=scratch, capture_output=True, env=env, timeout=240)
        elapsed = perf_counter_ns()-start
        ok = case != "invalid"
        require(proc.returncode == (0 if ok else 1) and not proc.stdout and obj.exists() == ok,
                (case, mode, proc.returncode, proc.stderr[-380:]))
        lines = EVENT.findall(proc.stderr)
        require(len(lines) == int(mode == "count"), "counter output")
        stderr = EVENT.sub(b"", proc.stderr)
        require(b"internal compiler error" not in stderr and (ok or b"error:" in stderr), "unexpected error")
        record = dict(output=digest(obj) if ok else None, diagnostics=sha256(stderr).hexdigest())
        if ok:
            obj.unlink()
        return elapsed, record, list(map(int, lines[0].split())) if lines else None

    data = dict(schema=1, sources=sources(), flags=FLAGS, programs=hashes, timings={}, outputs={}, counts={})
    for case in CASES:
        rows = []
        for order in ORDER:
            row = []
            for mode in order:
                ns, record, _ = compile_one(case, mode)
                require(data["outputs"].setdefault(case, record) == record, (case, "output changed"))
                row.append([mode, ns])
            rows.append(row)
        data["timings"][case] = rows
        print(case, "timed", len(rows), "pairs", flush=True)
    for case in CASES:
        _, record, counts = compile_one(case, "count")
        require(record == data["outputs"][case], (case, "observer changed output"))
        data["counts"][case] = counts
    for std in ("c++20", "c++23", "c++26"):
        for case in ("invalid", "mapped"):
            outputs = [compile_one(case, m, std)[1] for m in STEPS]
            require(outputs[0] == outputs[1], (case, std, "dialect mismatch"))
            data["outputs"][case+"-"+std] = outputs[0]
    return data


def verify(data):
    require(data["schema"] == 1 and data["sources"] == sources() and data["flags"] == FLAGS
            and set(data["programs"]) == {*STEPS, "count"} and len(set(data["programs"].values())) == 3
            and set(data["timings"]) == set(data["counts"]) == set(CASES), "wrong experiment")
    keys = {case+"-c++"+n for case in ("invalid", "mapped") for n in ("20", "23", "26")}
    require(set(data["outputs"]) == keys.union(CASES)
            and data["outputs"]["mapped"] == data["outputs"]["mapped-c++20"], "dialect set")
    hashes = list(data["programs"].values())
    for case, result in data["outputs"].items():
        hashes.append(result["diagnostics"])
        if case.startswith("invalid-"):
            require(result["output"] is None and result["diagnostics"] != sha256(b"").hexdigest(), "rejection")
        else:
            hashes.append(result["output"])
    require(all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in hashes), "digest")
    for name in CASES:
        measurements = {k: [] for k in STEPS}
        for row, expected in zip(data["timings"][name], ORDER, strict=True):
            require([v[0] for v in row] == expected, "compiler order")
            for mode, ns in row:
                require(type(ns) is int and ns > 0, "duration")
                measurements[mode].append(ns/1e6)
        fields = data["counts"][name]
        require(len(fields) == 5 and all(type(n) is int and n >= 0 for n in fields)
                and fields == sorted(fields, reverse=True) and fields[3] > 0, "mapping counts")
        a, b = [measurements[k] for k in STEPS]
        print(name, "median ms", round(median(a), 3), round(median(b), 3),
              "wins", sum(x > y for x, y in zip(a, b, strict=True)), "/", len(a), "counts", *fields)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--build", type=Path)
    args = parser.parse_args()
    if args.build:
        require(not args.report.exists(), "choose a fresh report")
        with TemporaryDirectory() as tmp:
            doc = measure(args.build.resolve(strict=True), Path(tmp))
        verify(doc)
        with args.report.open("x") as f:
            json.dump(doc, f, indent=2, sort_keys=True)
            f.write("\n")
    else:
        verify(json.loads(args.report.read_bytes()))
