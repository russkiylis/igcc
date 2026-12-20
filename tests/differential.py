#!/usr/bin/env python3
"""Differential sample of Debian's GCC tests. No dg directives or target programs run."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import random
import re
import subprocess as sp
import tempfile

p = argparse.ArgumentParser()
p.add_argument("output")
p.add_argument("--count", type=int, default=400, help="samples per language")
p.add_argument("--suite", type=Path, default=Path("/var/tmp/igcc/pgo/src/gcc/testsuite"))
p.add_argument("--jobs", type=int, default=4)
p.add_argument("--candidate", type=Path, help="override GCC's COMPILER_PATH instead of using igcc")
p.add_argument("--reference", type=Path, help="use original cc1/cc1plus with the installed igcc driver")
p.add_argument("--bindir", type=Path, default=Path("/usr/bin"), help="installed igcc/ig++ for --reference")
p.add_argument("--cxx", default="gnu++20", choices=["gnu++98", "gnu++11", "gnu++14", "gnu++17",
                                                 "gnu++20", "gnu++23", "gnu++26"])
args = p.parse_args()
if args.reference and args.candidate:
    p.error("use either --reference or --candidate")
if args.count <= 0 or args.jobs <= 0:
    p.error("use positive counts")
args.suite = args.suite.resolve(strict=True)
rng = random.Random(14020)
env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1760000000", IGCC_CACHE="0")
if args.reference:
    args.bindir = args.bindir.absolute()
    baseline = tempfile.TemporaryDirectory(prefix="igcc-control-")
    fingerprints = {}
    for tool, program in (("igcc", "cc1"), ("ig++", "cc1plus")):
        control = (args.reference/program).resolve(strict=True)
        (Path(baseline.name)/program).symlink_to(control)
        def frontend(extra):
            result = sp.check_output([args.bindir/tool, *extra, "-print-prog-name="+program],
                                     env=env, text=True)
            return Path(result.strip()).resolve(strict=True)
        trial = frontend([])
        if frontend(["-B"+baseline.name+"/"]) != control or trial.samefile(control):
            p.error("reference and candidate must select different front ends")
        fingerprints[program] = {k: hashlib.sha256(f.read_bytes()).hexdigest()
                                 for k, f in (("reference", control), ("trial", trial))}
if args.candidate:
    isolated = tempfile.TemporaryDirectory()
    for program in ("cc1", "cc1plus"):
        (Path(isolated.name)/program).symlink_to((args.candidate/program).resolve(strict=True))
    mapper = sp.check_output(["g++", "-print-prog-name=g++-mapper-server"], env=env, text=True)
    (Path(isolated.name)/"g++-mapper-server").symlink_to(Path(mapper.strip()).resolve(strict=True))
groups = [("gcc", "gnu89", "gcc.c-torture/execute/*.c"),
          ("g++", args.cxx, "g++.dg/**/*.C")]
cases = []
for driver, standard, pattern in groups:
    sources = sorted(f.relative_to(args.suite) for f in args.suite.glob(pattern)
                     if f.is_file() and f.stat().st_size <= 50000)
    for i, f in enumerate(rng.sample(sources, args.count)):
        cases.append((driver, standard, str(f), ["-O0", "-O2", "-Os", "-O3"][i % 4]))


def check(case):
    driver, standard, path, opt = case
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "test.o"
        flags = ["-std=" + standard, opt, "-frandom-seed=igcc", "-fdiagnostics-color=never",
                 "-fmax-errors=5", "-c", str(args.suite / path), "-o", str(out)]
        def result(cc, env, extra=()):
            out.unlink(missing_ok=True)
            run = sp.run([cc, *extra, *flags], cwd=d, capture_output=True, env=env, timeout=180)
            obj = hashlib.sha256(out.read_bytes()).hexdigest() if out.exists() else None
            return run.returncode, obj, run.stdout, run.stderr
        if args.reference:
            installed = args.bindir/("i"+driver)
            base = result(installed, env, ["-B"+baseline.name+"/"])
            trial = result(installed, env)
        else:
            base = result(driver, env)
            trial = (result(driver, env | {"COMPILER_PATH": isolated.name})
                     if args.candidate else result("i"+driver, env))
        ice = b"internal compiler error"
        if base != trial or base[0] not in (0, 1) or ice in base[3]:
            def describe(r):
                return [r[0], r[1], r[2][:240].decode(errors="replace"),
                        r[3][:800].decode(errors="replace")]
            detail = [path, opt, describe(base), describe(trial)]
            # GCC gives the assembler a randomly named .s file. Retain the
            # original diagnostics when only this generated name changes.
            def assembly_diagnostic(r):
                return re.sub(rb"(?m)^/tmp/cc[A-Za-z0-9]{6}\.s:", b"<tmp.s>:", r[3])
            if (base[:3] == trial[:3] == (1, None, b"") and
                    b": Assembler messages:" in base[3] and
                    assembly_diagnostic(base) == assembly_diagnostic(trial)):
                return driver, "assembler_temp_name", detail
            # Keep both raw backtraces. Expected compiler crashes are never
            # counted as valid objects or as ordinary negative tests.
            if (base[:3] == trial[:3] == (1, None, b"") and
                    ice in base[3] and ice in trial[3] and
                    b"dg-ice" in (args.suite / path).read_bytes() and
                    next(x for x in base[3].splitlines() if ice in x) ==
                    next(x for x in trial[3].splitlines() if ice in x)):
                return driver, "upstream_ice", detail
            return driver, "different_or_ice", detail
        if base[0] == 0 and not base[1]:
            raise ValueError(path)
        return driver, ("same_object" if base[0] == 0 else "same_rejection"), None


counts = {k: Counter() for k, *_ in groups}
errors = []
upstream = []
temp_names = []
with ThreadPoolExecutor(max_workers=args.jobs) as pool:
    for driver, status, detail in pool.map(check, cases):
        counts[driver][status] += 1
        if status == "assembler_temp_name":
            temp_names.append(detail)
        elif status == "upstream_ice":
            upstream.append(detail)
        elif detail:
            errors.append(detail)
if args.candidate:
    isolated.cleanup()
summary = dict(seed=14020, cases_sha256=hashlib.sha256(json.dumps(cases).encode()).hexdigest(),
               groups=groups, candidate=str(args.candidate or "installed"), results=counts,
               upstream_crashes=upstream, assembler_temp_names=temp_names, differences=errors)
if args.reference:
    baseline.cleanup()
    summary["frontends"] = fingerprints
Path(args.output).write_text(json.dumps(summary, indent=2) + "\n")
print(counts)
if errors:
    raise SystemExit(f"{len(errors)} differences, see {args.output}")
