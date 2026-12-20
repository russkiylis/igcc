#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise x86 target pragmas in real and synthetic system headers without running ISA-specific code."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile

from edge import DRIVERS, EMPTY, ENV, filehash, require


def batch(prefix, count=12):
    return "".join(f"static inline int {prefix}{i}(int n){{return n+{i};}}\n" for i in range(count))


HEADER = """#pragma GCC push_options
#pragma GCC target("sse4.2")
#ifndef __SSE4_2__
#error missing outer target
#endif
""" + batch("outer") + """
#pragma GCC push_options
#pragma GCC target("avx2")
#ifndef __AVX2__
#error missing inner target
#endif
""" + batch("inner") + """
/* EXTRA */
#pragma GCC pop_options
#if defined(__AVX2__) || !defined(__SSE4_2__)
#error missing outer target after pop
#endif
""" + batch("after") + """
#pragma GCC pop_options
"""
MAIN = """#include <x.h>
#if defined(__AVX2__) || defined(__SSE4_2__)
#error leaked target
#endif
int total(int x){return outer4(x)+inner5(x)+after6(x);}
"""
INTRINSICS = """#include <immintrin.h>
#pragma GCC push_options
#pragma GCC target("avx2")
__m256i sum(__m256i a,__m256i b){return _mm256_add_epi32(a,b);}
#pragma GCC pop_options
#ifdef __AVX2__
#error leaked avx2 after intrinsics
#endif
"""
CASES = {
    "ordinary": "",
    "separate": '#pragma GCC push_options\n#pragma GCC target("sse3","sse4.1")\n'
                + batch("two") + '#pragma GCC pop_options\n',
    "comma": '#pragma GCC push_options\n#pragma GCC target("avx2,popcnt")\n'
             + batch("comma") + '#pragma GCC pop_options\n',
    "optimize": '#pragma GCC push_options\n#pragma GCC optimize("O1")\n'
                + batch("different") + '#pragma GCC pop_options\n',
    "overlap": '__attribute__((target("popcnt"))) int explicit_isa(int n){return __builtin_popcount(n);}\n'
               '__attribute__((optimize("Os"))) int explicit_size(int n){return n*n;}\n',
    "reset": '#pragma GCC push_options\n#pragma GCC reset_options\n'
             + batch("reset") + '#pragma GCC pop_options\n',
    "external": "",
    "reclaim": "",
    "warn-system": '__attribute__((optimize("bad-option-igcc"))) int warn(int x){return x;}\n',
    "reject": '__attribute__((target("not-an-igcc-isa"))) int bad(int x){return x;}\n',
    "pch": "",
    "intrinsics": "",
}
FLAGS = {"debug": ["-O0", "-g"], "speed": ["-O2", "-fno-strict-aliasing"]}
CUSTOM = {
    "warn-system": ["-Wsystem-headers"],
    "reclaim": ["-fchecking=2", "--param=ggc-min-expand=0", "--param=ggc-min-heapsize=0"],
    "pch": ["-H", "-Werror=invalid-pch"],
}


def plan(suffixes):
    for suffix in suffixes:
        for mode in FLAGS:
            for name in CASES:
                yield "/".join((suffix, mode, name)), suffix, mode, name


def exercise(root, cmd, env, name, suffix):
    for path in ("inc/x.h.gch", "unit.o", "unit.d"):
        (root/path).unlink(missing_ok=True)
    if name == "pch":
        lang = "c++-header" if suffix == "cc" else "c-header"
        p = subprocess.run(cmd + ["-x", lang, "inc/x.h", "-o", "inc/x.h.gch"], cwd=root, env=env,
                           capture_output=True, timeout=90)
        require(p.returncode == 0 and not p.stdout and not p.stderr, ("pch", p.stderr[:250]))
    args = cmd + ["-c", "unit."+suffix, "-MD", "-MF", "unit.d", "-o", "unit.o"]
    p = subprocess.run(args, cwd=root, env=env, capture_output=True, timeout=90)
    if name == "pch":
        require(b"! inc/x.h.gch" in p.stderr, ("unused PCH", p.stderr[:240]))
        (root/"inc/x.h.gch").unlink()
    require(not p.stdout and b"internal compiler error" not in p.stderr and
            p.returncode == int(name == "reject"), (name, p.returncode, p.stderr[:300]))
    r = dict(status=p.returncode, stderr=sha256(p.stderr).hexdigest(),
             warnings=p.stderr.count(b"warning:"), errors=p.stderr.count(b"error:"),
             pch=b"! inc/x.h.gch" in p.stderr)
    for path in ("unit.d", "unit.o"):
        if (root/path).exists():
            r[path] = filehash(root/path)
    return r


def run(folder, cxx_only):
    folder = folder.resolve(strict=True)
    envs = [ENV, ENV | {"COMPILER_PATH": str(folder)}]
    suffixes = ["cc"] if cxx_only else list(DRIVERS)
    builds, rows = {}, {}
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root/"inc").mkdir()
        for label, suffix, mode, name in plan(suffixes):
            driver, exe, standard = DRIVERS[suffix]
            if exe not in builds:
                bins = [Path(subprocess.check_output([driver, "-print-prog-name="+exe], env=e, text=True).strip())
                        for e in envs]
                require(bins[1].samefile(folder/exe) and not bins[0].samefile(bins[1]), exe)
                builds[exe] = list(map(filehash, bins))
            (root/"inc/x.h").write_text(HEADER.replace("/* EXTRA */", CASES[name]))
            text = (INTRINSICS if name == "intrinsics" else "") + MAIN
            (root/("unit."+suffix)).write_text(text)
            cmd = [driver, "-std="+standard, "-Wall", "-Wextra", "-fdiagnostics-color=never",
                   "-frandom-seed=igcc", f"-fdebug-prefix-map={root}=/igcc/headers",
                   "-I" if name == "external" else "-isystem", "inc",
                   *FLAGS[mode], *CUSTOM.get(name, [])]
            for env in envs:
                row = exercise(root, cmd, env, name, suffix)
                require(rows.setdefault(label, row) == row, (label, rows[label], row))
    return dict(script=filehash(Path(__file__)), compilers=builds, rows=rows)


def check(data, compilers):
    require(data["script"] == filehash(Path(__file__)), "test drift")
    require(data["compilers"] == compilers and set(compilers) in ({"cc1plus"}, {"cc1", "cc1plus"}),
            "wrong binaries")
    require(all(a != b and re.fullmatch("[0-9a-f]{128}", a+b) for a, b in compilers.values()), "compiler IDs")
    tests = list(plan(["cc"] if len(compilers) == 1 else DRIVERS))
    require(set(data["rows"]) == {r[0] for r in tests}, "missing header tests")
    for label, _, _, name in tests:
        row = data["rows"][label]
        require(row["status"] == int(name == "reject") and (row["errors"] > 0) == (name == "reject")
                and (row["warnings"] > 0) == (name == "warn-system") and row["pch"] == (name == "pch")
                and ("unit.o" in row) == (name != "reject")
                and (row["stderr"] != EMPTY) == (name in {"pch", "warn-system", "reject"}), (label, row))
        for field in ["stderr", "unit.d"] + (["unit.o"] if name != "reject" else []):
            require(re.fullmatch("[0-9a-f]{64}", row[field]), (label, field))
    print(len(tests), "matching system header cases")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("--run", type=Path, metavar="FRONTENDS")
    parser.add_argument("--cxx-only", action="store_true")
    args = parser.parse_args()
    if args.run:
        report = run(args.run, args.cxx_only)
        check(report, report["compilers"])
        with args.result.open("x") as output:
            json.dump(report, output, indent=2)
            output.write("\n")
    else:
        report = json.loads(args.result.read_text())
        check(report, report["compilers"])
