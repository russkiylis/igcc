#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare baseline, disabled and traced cc1plus on the same in-memory test."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile

from check import load, require, summary

SOURCE = b"""
extern "C" void sink(const char *, double);
template<int N> __attribute__((noinline)) void part(double x) {
    sink("shared", x * 1.125 + N);
}
void left(double x) { part<7>(x); sink("shared", x * 1.125); }
void right(double x) {
    try { part<7>(x); sink("other", x * 1.125); }
    catch (int) { sink("shared", 6.375); }
}
"""


def run(driver, flags, source, dest, log=None):
    env = dict(os.environ, LC_ALL="C", TMPDIR=str(dest))
    for name in ("IGCC_VARASM_LOG", "GCC_EXEC_PREFIX", "COMPILER_PATH", "LIBRARY_PATH"):
        env.pop(name, None)
    if log:
        env["IGCC_VARASM_LOG"] = str(log)
    proc = subprocess.run([driver, "-std=c++17", "-nostdinc", "-fPIC", *flags, "-x", "c++", "-S", "-o", "-", "-"],
                          cwd=dest, input=source, env=env, capture_output=True, timeout=90)
    require(proc.returncode == 0 and not proc.stderr and proc.stdout, "compiler failed or warned")
    return proc.stdout


def smoke(driver, control, bulk=False):
    results = {}
    source = SOURCE
    if bulk:
        source += b"\n".join(
            (f'void f{i}(double x) {{ sink("group{i%6}", x * {i}.1125); part<{i%11}>(x); }}').encode()
            for i in range(96))
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp).resolve()
        for opt in ("-O0", "-O2"):
            flags = [opt, "-ffunction-sections"]
            if bulk:
                flags.append("-g")
            ordinary = run(control, flags, source, dest)
            require(run(driver, flags, source, dest) == ordinary, "changed assembly without tracing")
            log = dest / (opt + ".bin")
            require(run(driver, flags, source, dest, log) == ordinary, "changed assembly with tracing")
            rows = load(log)
            tags = {r[0] for r in rows}
            require({3, 4, 5, 6, 8, 9, 12, 13, 19} <= tags, "missing tree, RTL or function events")
            second = dest / (opt + ".repeat")
            require(run(driver, flags, source, dest, second) == ordinary and load(second) == rows,
                    "unstable assembly or event sequence")
            results[opt] = dict(assembly=sha256(ordinary).hexdigest(), **summary(rows))
    return results


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("driver", type=Path)
    parser.add_argument("--bulk", action="store_true", help="add 96 callers and -g")
    parser.add_argument("--control", type=Path, default=Path("/usr/lib/igcc/toolchains/16/bin/g++"))
    args = parser.parse_args()
    try:
        print(json.dumps(smoke(args.driver.absolute(), args.control.absolute(), args.bulk), sort_keys=True))
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, "rejected: " + (str(error) if isinstance(error, ValueError) else "compiler or trace") + "\n")
