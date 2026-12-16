#!/usr/bin/env python3
"""Record exact GCC GC requests, rounding and scans. Instrumented binaries are not timed."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"scopes"))
sys.path.insert(0, str(HERE.parents[1]/"bench/edit"))
from corpus import Unit, select, sha
from fixture import Project
from timing import ENV, MODES


def channel(top, tmp):
    fixture = Project(tmp/"fixture", "qt", 17)
    fixture.create()
    plot, = (top/"upstream").glob("qcustomplot-*")
    inc = subprocess.check_output(["pkg-config", "--cflags", "Qt5Widgets", "Qt5PrintSupport", "eigen3"],
                                  text=True)
    return Unit("channel", fixture.path/"channel00007.cpp",
                ("-std=c++20", "-fPIC", "-DHAVE_QCUSTOMPLOT", "-I"+str(plot), *shlex.split(inc)),
                "fixture")


def validate(counts, bins):
    c = counts
    if len(bins) != len({row[0] for row in bins}) or not bins:
        raise ValueError("empty or duplicate bin")
    for n, calls, requested, rounded in bins:
        if not (0 <= n <= 4096 and calls > 0 and rounded >= requested >= n*calls and
                (n == 4096 or (requested == n*calls and rounded % calls == 0))):
            raise ValueError("bad size bin")
    if (any(type(v) is not int or v < 0 for v in c.values()) or
            [sum(row[i] for row in bins) for i in (1, 2, 3)] !=
            [c["allocs"], c["requested"], c["rounded"]] or
            not c["pages"] == c["reused"]+c["misses"] or
            c["pages"] > c["allocs"] or c["same"] > c["reused"] or
            c["steps"] < max(c["big_steps"], c["max_steps"], c["reused"]) or
            c["rescans"]+c["pages"] > c["allocs"] or c["discarded_again"] > c["returns"] or
            c["misses"] < c["fresh"] or c["fresh"] < c["fallbacks"]):
        raise ValueError("inconsistent counts")


def parse(stderr):
    totals = []
    bins = []
    messages = []
    for line in stderr.splitlines(keepends=True):
        if line.startswith(b"igcc-ggc-v1 "):
            totals.append(dict((k, int(v)) for k, v in
                               (x.split("=") for x in line.decode().split()[1:])))
        elif line.startswith(b"igcc-ggc-bin "):
            bins.append(list(map(int, line.split()[1:])))
        else:
            messages.append(line)
    counts, = totals
    validate(counts, bins)
    return counts, bins, b"".join(messages)


def summary(row):
    c = row["counts"]
    wasted = sorted(((total-request, size) for size, n, request, total in row["bins"]), reverse=True)
    print(row["name"], row["mode"], "requests", c["allocs"], "MiB", round(c["rounded"]/2**20, 1),
          "overhead%", round(100*(1-c["requested"]/c["rounded"]), 2),
          "scans", c["steps"], "max", c["max_steps"], "collections", c["collections"],
          "discarded twice", c["discarded_again"],
          "top waste KiB", *(f"{n}:{s//1024}" for s, n in wasted[:6]), flush=True)


def collect(top, temp, label, output, cases, modes, parameters):
    folder = top/"frontends"/label
    env = ENV | {"COMPILER_PATH": str(folder), "IGCC_PAGE_AUDIT": "1"}
    driver = Path("/usr/bin/g++-14")
    resolved = subprocess.check_output([driver, "-print-prog-name=cc1plus"], text=True, env=env)
    if not (folder/"cc1plus").samefile(resolved.strip()):
        raise ValueError("wrong compiler")
    report = dict(driver=sha(driver), frontend=sha(folder/"cc1plus"), patch=sha(HERE/"counts.patch"),
                  options=parameters, columns=["request up to 4095 or 4096+", "calls", "requested", "rounded"],
                  units=[])
    corpus = select(top, temp, cases=["project"], qt=True) + [channel(top, temp)]
    if set(cases) - {unit.name for unit in corpus}:
        raise ValueError("unknown unit")
    for unit in corpus:
        if cases and unit.name not in cases:
            continue
        for mode in modes:
            obj = temp/"unit.o"
            obj.unlink(missing_ok=True)
            cmd = [driver, *unit.flags, "-frandom-seed=igcc", "-fdiagnostics-color=never",
                   *parameters, *MODES[mode], *(["-o", obj.name] if mode != "syntax" else []), unit.source]
            r = subprocess.run(cmd, cwd=temp, env=env, capture_output=True, timeout=600)
            if r.returncode or r.stdout or obj.exists() != (mode != "syntax"):
                raise ValueError((unit.name, r.stderr[:1500]))
            counts, bins, diag = parse(r.stderr)
            row = unit.details()
            row["flags"] = [s.replace(str(top), "$TOP") for s in row["flags"]]
            row.update(mode=mode, counts=counts, bins=bins, stderr=sha256(diag).hexdigest(),
                       object_sha256=sha(obj) if obj.exists() else None)
            report["units"].append(row)
            summary(row)
    output.write_text(json.dumps(report, separators=(",", ":"))+"\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("top", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--label", default="gc-audit")
    p.add_argument("--case", action="append", default=[])
    p.add_argument("--mode", choices=MODES, action="append")
    p.add_argument("--param", action="append", default=[])
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="igcc-gc-") as d:
        collect(args.top.resolve(), Path(d), args.label, args.output, args.case, args.mode or ["syntax"],
                ["--param="+f for f in args.param])
