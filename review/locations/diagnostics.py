#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare source locations, diagnostics and objects through two private cc1plus binaries."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

from probe import check_build, load, quick, require

HEADER = """#ifndef RANGE_H
#define RANGE_H
#define ADD_TO(x,y) ((x) + (y))
#define SHIFTED(x) ADD_TO((x), 3)
#define CHECK(x) SHIFTED(x)
template <int N> struct Value { static constexpr int v = CHECK(N); };
""" + "".join(f"static_assert(Value<{i}>::v == {i + 3});\n" for i in range(1700)) + "#endif\n"

SOURCE = """#include "ranges.h"
#line 380 "generated/channel.cpp"
int calc(int x) {
  return CHECK(x) + Value<33>::v;
}
"""
CASES = {
    "ok": "",
    "warning": "int signed_test(int x, unsigned u) { return CHECK(x) < u; }\n",
    "error": "struct Wrong {}; int broken() { return CHECK(Wrong{}); }\n",
    "deferred": "template<class T> int bad(T x) { return CHECK(x); }\n"
                "struct X {}; int trigger = bad(X{});\n",
    "unicode": 'int tabbed() {\treturn /* граница */ CHECK(missing_name); }\n',
    "column": 'int wide() { return ' + " " * 4500 + "CHECK(absent); }\n",
}


def exercise(path, mode, pch, root):
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1760000000",
               COMPILER_PATH=str(path), CCACHE_DISABLE="1", IGCC_CACHE="0")
    driver = "/usr/bin/g++-14"
    used = subprocess.check_output([driver, "-print-prog-name=cc1plus"], env=env, cwd=root, text=True)
    require((path / "cc1plus").samefile(used.strip()), "wrong frontend")
    flags = [driver, "-std=c++20", "-O2", "-g", "-Wall", "-fdiagnostics-color=never",
             "-frandom-seed=igcc", "-fno-diagnostics-show-option", "-ftrack-macro-expansion=" + str(mode)]
    def call(*cmd):
        p = subprocess.run([*flags, *cmd], capture_output=True, cwd=root, env=env, timeout=60)
        require(not p.stdout and b"internal compiler error" not in p.stderr, p.stderr[-500:])
        return p

    precompiled = root / "ranges.h.gch"
    require(not precompiled.exists(), "unexpected header image")
    if pch:
        p = call("-x", "c++-header", "ranges.h", "-o", precompiled.name)
        require(p.returncode == 0 and not p.stderr and precompiled.is_file(), p.stderr[-500:])
    results = {}
    for name, extra in CASES.items():
        (root / "case.cc").write_text(SOURCE + extra)
        p = call("-H", "-Werror=invalid-pch", "-MMD", "-MF", "case.d", "-c", "case.cc", "-o", "case.o")
        lines = p.stderr.splitlines()
        require(any(s.startswith(b"! ") and s.endswith(b"ranges.h.gch") for s in lines) == pch, lines[:2])
        good = name in ("ok", "warning")
        require(p.returncode == int(not good), (name, p.returncode, p.stderr[-360:]))
        require((b"warning:" in p.stderr) == (name == "warning") and
                (b"error:" in p.stderr) == (not good), "wrong diagnostics for " + name)
        if name != "ok":
            require(b"generated/channel.cpp:" in p.stderr, "missing remapped position")
        result = results[name] = dict(status=p.returncode, stderr=sha256(p.stderr).hexdigest())
        for item in ("case.d", "case.o"):
            file = root / item
            require(file.exists() == (good or item == "case.d"), "unexpected output " + item)
            if file.exists():
                result[item] = quick.digest(file)
                file.unlink()
    if pch:
        precompiled.unlink()
    return results


def run(out, name):
    builds = {k: load(out / k / "verified.json") for k in ("control", name)}
    check_build(builds["control"], builds[name], name)
    for k, info in builds.items():
        require(info["cc1plus"] == quick.digest(out / k / "cc1plus"), k)
    rows = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        (root / "ranges.h").write_text(HEADER)
        for mode in (0, 1, 2):
            for pch in (False, True):
                key = f"{mode}-" + ("pch" if pch else "plain")
                base, actual = [exercise(out / k, mode, pch, root) for k in builds]
                require(base == actual, (key, [n for n in CASES if base[n] != actual[n]]))
                rows[key] = base
                print(key, len(base), "matches", flush=True)
    return dict(builds=builds, rows=rows, test=quick.digest(Path(__file__)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("variant", choices=("locindex", "locorder"))
    parser.add_argument("result", type=Path)
    opts = parser.parse_args()
    require(not opts.result.exists(), "result already exists")
    report = run(opts.out.resolve(), opts.variant)
    with opts.result.open("x") as file:
        json.dump(report, file, indent=2, sort_keys=True)
        file.write("\n")
