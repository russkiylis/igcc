#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise each spelling of a C dialect in the GCC 16.2 option table."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import re
from subprocess import run
from tempfile import TemporaryDirectory

from standards import BIN, PREFIX, SOURCE_SHA, digest, environment, require

NAMES = {"89": 0, "90": 0, "99": 199901, "9x": 199901, "11": 201112,
         "1x": 201112, "17": 201710, "18": 201710, "23": 202311,
         "2x": 202311, "2y": 202500}
CODES = {"1990": 0, "199409": 199409, "1999": 199901, "199x": 199901,
         "2011": 201112, "2017": 201710, "2018": 201710, "2024": 202311}
DIALECTS = {prefix + suffix: (v, prefix == "c")
            for prefix in ("c", "gnu") for suffix, v in NAMES.items()}
DIALECTS.update({"iso9899:" + k: (v, True) for k, v in CODES.items()})
CASES = {mode: (["-std="+mode], *v) for mode, v in DIALECTS.items()}
CASES.update(default=([], 202311, False), ansi=(["-ansi"], 0, True))
PROBE = r"""
#include <stdio.h>
#ifndef __STDC_VERSION__
# define __STDC_VERSION__ 0L
#endif
#if __STDC_VERSION__ >= 199901L
static inline int f(int n) {
    int t = 0;
    for (int i=0; i<n; ++i) t += i;
    return t;
}
#else
static int f(int n) { return n*(n-1)/2; }
#endif
#if __STDC_VERSION__ >= 201112L
_Static_assert(_Generic(3, int: 1, default: 0), "generic");
#endif
#if __STDC_VERSION__ >= 202311L
constexpr int answer = 42;
static_assert(answer == 42);
#endif
int main(void) {
    printf("%ld %d\n", (long)__STDC_VERSION__, f(7));
    return 0;
}
"""


def exercise(args, tmp):
    raw = (args.source/"gcc/c-family/c.opt").read_bytes()
    require(digest(raw) == SOURCE_SHA and set(re.findall(r"^std=([^\s+]+)$", raw.decode(), re.M))
            == set(DIALECTS), "C dialect manifest changed")
    (tmp/"ref").mkdir()
    (tmp/"ref/cc1").symlink_to(args.original.resolve(strict=True))
    (tmp/"probe.c").write_text(PROBE)
    (tmp/"bad.c").write_text("int f(void) { return missing_name; }\n")
    env = environment(tmp)

    def cmd(tool, *flags, ok=True):
        p = run([*tool, *flags], cwd=tmp, env=env, capture_output=True, input=b"", timeout=90)
        require((p.returncode == 0) == ok, (flags, p.returncode, p.stderr[-600:]))
        return p.returncode, p.stdout, p.stderr

    ref = [PREFIX/"bin/gcc", "-B"+str(tmp/"ref")+"/"]
    test = [BIN/"igcc"]
    front = Path(cmd(test, "-print-prog-name=cc1")[1].decode().strip())
    require(Path(cmd(ref, "-print-prog-name=cc1")[1].decode().strip()).samefile(args.original),
            "foreign original")
    require(cmd(test, "-dumpfullversion")[1] == b"16.2.0\n", "version")
    data = dict(schema=1, target=cmd(test, "-dumpmachine")[1].decode().strip(), source=SOURCE_SHA,
                probe=digest(PROBE.encode()), frontend=digest(front.read_bytes()),
                reference=digest(args.original.read_bytes()), rows={})
    for mode, (flags, code, strict) in CASES.items():
        records = []
        for tool in (ref, test):
            macros = cmd(tool, *flags, "-x", "c", "-E", "-dM", "-")
            diagnostics = cmd(tool, *flags, "-fsyntax-only", "bad.c", ok=False)
            for path in ("probe.o", "probe.d", "exe"):
                (tmp/path).unlink(missing_ok=True)
            result = cmd(tool, *flags, "-Wall",
                         "-frandom-seed=igcc", "-O2", "-g", "-MD", "-c", "probe.c", "-o", "probe.o")
            cmd(tool, "probe.o", "-o", "exe")
            output = cmd(["./exe"])
            records.append((macros, diagnostics, result, (tmp/"probe.o").read_bytes(),
                            (tmp/"probe.d").read_bytes(), output))
        require(records[0] == records[1], (mode, "different C outputs"))
        macros, diag, _, obj, dep, out = records[1]
        require((b"#define __STRICT_ANSI__ 1" in macros[1]) == strict and
                b"missing_name" in diag[2] and out == (0, f"{code} 21\n".encode(), b""), mode)
        data["rows"][mode] = dict(code=code, strict=strict, macros=digest(macros[1]),
                                  diagnostics=digest(diag[2]), object=digest(obj), dependencies=digest(dep))
    return data


def check(data, info):
    require(data["source"] == SOURCE_SHA and data["probe"] == digest(PROBE.encode())
            and list(data["rows"]) == list(CASES), "different C inputs")
    for mode, (_, code, strict) in CASES.items():
        r = data["rows"][mode]
        require((r["code"], r["strict"]) == (code, strict) and all(
                re.fullmatch(r"[0-9a-f]{64}", r[k]) for k in ("macros", "diagnostics", "object", "dependencies")),
                mode)
    if info:
        require(data["frontend"]+"  cc1" in info.read_text().splitlines(), "different compiler")
    print(data["target"], len(DIALECTS), "C spellings,", len(CASES), "configurations")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    p.add_argument("--source", type=Path)
    p.add_argument("--original", type=Path)
    p.add_argument("--info", type=Path)
    args = p.parse_args()
    if args.source:
        if not args.original or args.report.exists():
            p.error("supply a new report and the vanilla cc1")
        with TemporaryDirectory(prefix="igcc-c-") as work:
            result = exercise(args, Path(work))
        check(result, args.info)
        with args.report.open("x") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
    else:
        check(json.loads(args.report.read_text()), args.info)
