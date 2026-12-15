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
import subprocess as sp
import tempfile

p = argparse.ArgumentParser()
p.add_argument("output")
p.add_argument("--count", type=int, default=400, help="samples per language")
p.add_argument("--suite", type=Path, default=Path("/var/tmp/igcc/pgo/src/gcc/testsuite"))
p.add_argument("--jobs", type=int, default=4)
p.add_argument("--candidate", type=Path, help="override GCC's COMPILER_PATH instead of using igcc")
args = p.parse_args()
rng = random.Random(14020)
env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1760000000", IGCC_CACHE="0")
groups = [("gcc", "gnu89", "gcc.c-torture/execute/*.c"),
          ("g++", "gnu++20", "g++.dg/**/*.C")]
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
        def result(cc, env):
            out.unlink(missing_ok=True)
            run = sp.run([cc, *flags], cwd=d, capture_output=True, env=env, timeout=45)
            obj = hashlib.sha256(out.read_bytes()).hexdigest() if out.exists() else None
            return run.returncode, obj, run.stdout, run.stderr
        base = result(driver, env)
        trial = (result(driver, env | {"COMPILER_PATH": str(args.candidate)})
                 if args.candidate else result("i"+driver, env))
        if base != trial or base[0] not in (0, 1) or b"internal compiler error" in base[3]:
            def describe(r):
                return [r[0], r[1], r[2][:240].decode(errors="replace"),
                        r[3][:800].decode(errors="replace")]
            return driver, "different_or_ice", [path, opt, describe(base), describe(trial)]
        if base[0] == 0 and not base[1]:
            raise ValueError(path)
        return driver, ("same_object" if base[0] == 0 else "same_rejection"), None


counts = {k: Counter() for k, *_ in groups}
errors = []
with ThreadPoolExecutor(max_workers=args.jobs) as pool:
    for driver, status, detail in pool.map(check, cases):
        counts[driver][status] += 1
        if detail:
            errors.append(detail)
summary = dict(seed=14020, cases_sha256=hashlib.sha256(json.dumps(cases).encode()).hexdigest(),
               groups=groups, candidate=str(args.candidate or "installed"), results=counts, differences=errors)
Path(args.output).write_text(json.dumps(summary, indent=2) + "\n")
print(counts)
if errors:
    raise SystemExit(f"{len(errors)} differences, see {args.output}")
