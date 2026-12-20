#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare option stacks, x86 target attributes and compiler messages with Debian GCC 14."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile

BASE = """#if defined(__AVX2__)
#error Unexpected ISA before pragma
#endif
#pragma GCC push_options
#pragma GCC target("avx2")
#ifndef __AVX2__
#error target macro not enabled
#endif
int plus(int x) {return x+1;}
#pragma GCC push_options
#pragma GCC optimize("O2")
#ifndef __OPTIMIZE__
#error optimize macro not enabled
#endif
int times(int x) {return x*2;}
#pragma GCC pop_options
#ifndef __AVX2__
#error target macro lost
#endif
#pragma GCC reset_options
#ifdef __AVX2__
#error target macro not reset
#endif
#pragma GCC pop_options
int call(int x) {return times(plus(x));}
"""
CASES = {
    "macros": (BASE, "ok"),
    "stack": (BASE.replace("#error optimize macro not enabled", "enum { deferred_macro = 1 };"), "ok"),
    "variants": ("""#pragma GCC push_options
#pragma GCC target("sse4.2")
__attribute__((target("no-avx2"))) int mixed(int x) { return x+1; }
__attribute__((optimize(3))) int fast(int x) { return mixed(x*2); }
#pragma GCC pop_options
__attribute__((optimize("no-strict-aliasing","O0"))) int precise(int x){ return fast(x); }
""", "ok"),
    "align": ("""#pragma GCC push_options
#pragma GCC optimize("align-functions=32","O2")
int aligned(int x) {return x*9;}
#pragma GCC pop_options
__attribute__((optimize("align-functions=16"))) int next(int x){return aligned(x);}
""", "ok"),
    "clones": ('__attribute__((target_clones("sse4.2","default"))) int work(int x){return x+2;}\n', "ok"),
    "repeated": ("#pragma GCC push_options\n#pragma GCC target(\"avx2\")\n"
                 + "".join(f"int f{i}(int x){{return x+{i};}}\n" for i in range(100))
                 + "#pragma GCC pop_options\n", "ok"),
    "pragma-warning": ('#pragma GCC pop_options\nint value;\n', "warning"),
    "opt-warning": ('__attribute__((optimize("bad-igcc-test"))) int w(int x){return x;}\n', "warning"),
    "target-error": ('__attribute__((target("bad-igcc-test"))) int bad(void){return 0;}\n', "error"),
    "nested-error": ('#pragma GCC push_options\n#pragma GCC target("avx2")\n'
                     '__attribute__((target("bad-igcc-test"))) int bad(void){return 0;}\n'
                     '#pragma GCC pop_options\n', "error"),
}
FLAGS = {"debug": ["-O0", "-g"], "speed": ["-O2", "-falign-functions=16"],
         "size": ["-Os", "-ffunction-sections", "-fno-strict-aliasing"]}
DRIVERS = {"c": ("/usr/bin/gcc-14", "cc1", "gnu17"), "cc": ("/usr/bin/g++-14", "cc1plus", "gnu++20")}
ENV = dict(LC_ALL="C", PATH="/usr/bin:/bin", SOURCE_DATE_EPOCH="1760000000",
           IGCC_CACHE="0", CCACHE_DISABLE="1")
EMPTY = sha256(b"").hexdigest()


def require(value, problem):
    if not value:
        raise ValueError(problem)


def filehash(path):
    return sha256(path.read_bytes()).hexdigest()


def plan():
    for suffix in DRIVERS:
        for mode in FLAGS:
            for name, (source, status) in CASES.items():
                # g++-14 at -O0 does not set __OPTIMIZE__ at this point in the C++ token stream.
                # Keep this stock rejection visible, plus a separate successful nested-stack case.
                expected = "error" if (suffix, mode, name) == ("cc", "debug", "macros") else status
                yield f"{suffix}/{mode}/{name}", suffix, mode, source, expected


def run(folder):
    folder = folder.resolve(strict=True)
    environments = [ENV, ENV | {"COMPILER_PATH": str(folder)}]
    builds = {}
    for driver, exe, _ in DRIVERS.values():
        bins = [Path(subprocess.check_output([driver, "-print-prog-name="+exe], env=e, text=True).strip())
                for e in environments]
        require(bins[1].samefile(folder/exe) and not bins[0].samefile(bins[1]), exe)
        builds[exe] = list(map(filehash, bins))
    rows = {}
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        files = [root/"unit.o", root/"unit.d"]
        for label, suffix, mode, source, _ in plan():
            filename = "input." + suffix
            (root/filename).write_text(source)
            driver, _, standard = DRIVERS[suffix]
            cmd = [driver, "-std="+standard, "-Wall", "-Wextra", "-Wpragmas", "-Wattributes",
                   "-fdiagnostics-color=never", "-frandom-seed=igcc", *FLAGS[mode], "-MD",
                   f"-fdebug-prefix-map={root}=/igcc/options",
                   "-MF", "unit.d", "-o", "unit.o", "-c", filename]
            for env in environments:
                for f in files:
                    f.unlink(missing_ok=True)
                p = subprocess.run(cmd, cwd=root, env=env, capture_output=True, timeout=60)
                require(not p.stdout and b"internal compiler error" not in p.stderr, label)
                row = {f.name: filehash(f) for f in files if f.exists()}
                row.update(status=p.returncode, stderr=sha256(p.stderr).hexdigest(),
                           warnings=p.stderr.count(b"warning:"), errors=p.stderr.count(b"error:"))
                require(rows.setdefault(label, row) == row, (label, rows[label], row))
    return dict(script=filehash(Path(__file__)), compilers=builds, rows=rows)


def check(data, candidate):
    require(data["script"] == filehash(Path(__file__)), "test changed")
    require(set(data["compilers"]) == {"cc1", "cc1plus"}, "missing compiler")
    for exe, pair in data["compilers"].items():
        require(len(pair) == 2 and pair[1] == candidate[exe] and pair[0] != pair[1], exe)
    require(set(data["rows"]) == {row[0] for row in plan()}, "incomplete cases")
    for label, _, _, _, status in plan():
        r = data["rows"][label]
        require(r["status"] == int(status == "error") and ("unit.o" in r) == (status != "error")
                and (r["stderr"] == EMPTY) == (status == "ok")
                and (r["errors"] > 0) == (status == "error")
                and (status != "warning" or r["warnings"] > 0), (label, r))
        for field in ("stderr", "unit.d", "unit.o"):
            if field == "unit.o" and status == "error":
                continue
            require(re.fullmatch("[a-f0-9]{64}", r[field]), label)
    print(len(data["rows"]), "matching C and C++ cases")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("result", type=Path)
    p.add_argument("--run", type=Path, metavar="FRONTENDS")
    args = p.parse_args()
    if args.run:
        result = run(args.run)
        with args.result.open("x") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
    data = json.loads(args.result.read_text())
    check(data, {k: v[1] for k, v in data["compilers"].items()})
