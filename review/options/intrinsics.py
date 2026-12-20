#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare x86 header costs with the same GCC driver, plus Clang as a separate compiler."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import tempfile
import time

from edge import DRIVERS, ENV, EMPTY, filehash, require

HERE = Path(__file__).resolve().parent
GATHER = ("gcc.target/i386/avx2-i32gatherd256-1.c",
          "305a0ce53eba8aaae0002f9fa6a32e7721092f6c67f499f838151ae145141266")
MUL = ("g++.target/i386/pr113560.C",
       "ec39c214418ccfad03ae6693a0a64274e59daecab24ffe88119cdbc3da7680cd")
CLONES = ("g++.target/i386/mvc4.C",
          "92b9977659695b6e47777be2995230163cf7bf3297dfae2c91a1a305bb734224")
PLAIN = b"int sum(int a, int b){return a+b;}\n"
SSE = b"#include <emmintrin.h>\n__m128i sum(__m128i a,__m128i b){return _mm_add_epi32(a,b);}\n"
CASES = {
    "plain": ("c", PLAIN, ["-O2"]),
    "sse2": ("c", SSE, ["-O2"]),
    "gather": ("c", GATHER, ["-O2", "-mavx2"]),
    "gather-warnings": ("c", GATHER, ["-O2", "-mavx2", "-Wsystem-headers"]),
    "clones": ("cc", CLONES, ["-mavx"]),
    "mul": ("cc", MUL, ["-O3", "-ffast-math", "-std=c++23", "-march=znver4"]),
}
VERSIONS = ("gcc", "pilot", "exp3", "exp4", "exp5", "clang")
FLAGS = ["-MD", "-MF", "unit.d", "-o", "unit.o", "-c"]


def schedule():
    order = list(VERSIONS)
    yield order
    for direction in (order, order[::-1]):
        for i in range(len(order)):
            yield direction[i:] + direction[:i]


def command(frontends, name, lang):
    if name == "clang":
        return ("/usr/bin/clang-19" if lang == "c" else "/usr/bin/clang++-19"), ENV
    return DRIVERS[lang][0], ENV if name == "gcc" else ENV | {"COMPILER_PATH": str(frontends/name)}


def binaries(frontends):
    result = {}
    for lang, (_, exe, _) in DRIVERS.items():
        result[exe] = {}
        for name in VERSIONS:
            driver, env = command(frontends, name, lang)
            path = Path(driver)
            if name != "clang":
                path = Path(subprocess.check_output([driver, "-print-prog-name="+exe], env=env, text=True).strip())
                if name != "gcc":
                    require(path.samefile(frontends/name/exe), "wrong program")
            result[exe][name] = filehash(path)
    return result


def run(frontends, suite):
    frontends = frontends.resolve(strict=True)
    data = dict(script=filehash(Path(__file__)), compilers=binaries(frontends), cases={})
    for label, (lang, source, flags) in CASES.items():
        body = source if isinstance(source, bytes) else (suite/source[0]).read_bytes()
        if not isinstance(source, bytes):
            require(sha256(body).hexdigest() == source[1], "unexpected GCC source")
        case = data["cases"][label] = dict(digest=sha256(body).hexdigest(), flags=flags, rounds=[], outputs={})
        with tempfile.TemporaryDirectory() as d:
            cwd = Path(d)
            unit = "unit."+lang
            (cwd/unit).write_bytes(body)
            for order in schedule():
                samples = {}
                for name in order:
                    driver, env = command(frontends, name, lang)
                    for path in ("unit.o", "unit.d"):
                        (cwd/path).unlink(missing_ok=True)
                    start = time.perf_counter_ns()
                    p = subprocess.run([driver, *flags, *FLAGS, unit], cwd=cwd, env=env,
                                       capture_output=True, timeout=30)
                    samples[name] = time.perf_counter_ns() - start
                    require(not p.returncode and not p.stdout, (label, name, p.stderr[:300]))
                    outputs = dict(obj=filehash(cwd/"unit.o"), dep=filehash(cwd/"unit.d"),
                                   stderr=sha256(p.stderr).hexdigest())
                    require(case["outputs"].setdefault(name, outputs) == outputs, "unstable outputs")
                case["rounds"].append(samples)
        print(label, "done", flush=True)
    return data


def check(data, local=True):
    require(data["script"] == filehash(Path(__file__)) and data["cases"].keys() == CASES.keys(), "cases")
    require(set(data["compilers"]) == {"cc1", "cc1plus"}, "frontends")
    for exe, bins in data["compilers"].items():
        require(set(bins) == set(VERSIONS) and len(set(bins.values())) == len(VERSIONS)
                and all(re.fullmatch(r"[a-f0-9]{64}", v) for v in bins.values()), "binaries")
        if local:
            paths = {"pilot": HERE.parent/"locations/full", "exp3": HERE.parent/"locations/full",
                     "exp4": HERE/"full", "exp5": HERE/"x86"}
            for name, d in paths.items():
                require(bins[name] + "  " + exe in (d/(name+".sha256")).read_text().splitlines(), name)
            gcc = json.loads((HERE/"x86/edge.json").read_text())["compilers"][exe][0]
            require(gcc == bins["gcc"], "different GCC")
    print("milliseconds", *VERSIONS, "paired exp5/exp3 and wins")
    for label, (_, source, flags) in CASES.items():
        case = data["cases"][label]
        expected = sha256(source).hexdigest() if isinstance(source, bytes) else source[1]
        require(case["digest"] == expected and case["flags"] == flags, label)
        out = case["outputs"]
        require(set(out) == set(VERSIONS) and all(out[n] == out["gcc"] for n in VERSIONS[:-1]), label)
        for row in out.values():
            require(set(row) == {"dep", "obj", "stderr"} and
                    all(re.fullmatch("[a-f0-9]{64}", s) for s in row.values()) and
                    row["obj"] != EMPTY and row["dep"] != EMPTY, "compiler output")
        for order, values in zip(schedule(), case["rounds"], strict=True):
            require(list(values) == order and all(type(n) is int and n > 0 for n in values.values()), "round")
        samples = case["rounds"][1:]
        ms = [median(v[n] for v in samples)/1e6 for n in VERSIONS]
        pairs = [v["exp5"]/v["exp3"] for v in samples]
        print(label, *(f"{t:.2f}" for t in ms), f"{median(pairs)-1:+.2%}", sum(x < 1 for x in pairs))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--run", type=Path, nargs=2, metavar=("FRONTENDS", "TESTSUITE"))
    args = parser.parse_args()
    if args.run:
        report = run(*args.run)
        check(report, False)
        with args.file.open("x") as output:
            json.dump(report, output, indent=2)
            output.write("\n")
    else:
        check(json.loads(args.file.read_text()))
