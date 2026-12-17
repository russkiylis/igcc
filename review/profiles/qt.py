#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Profile the seven long commands of the eight-file Qt screen, never the timing run."""
import argparse
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

import self as sampler

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "bench/github"))
import quick
from quick import require

SKIP = "resources"  # ~18 ms, well below the 100-sample quality floor.
SAMPLER = b"igcc-self "


def reference():
    return json.loads((HERE.parent / "members/result.json").read_text())["builds"]["control"]["cc1plus"]


def workload():
    manifest = json.loads(quick.LIST.read_text())
    saved = json.loads((quick.BASE / "quick.json").read_text())
    quick.check_reference(manifest, saved)
    return manifest, saved["archive_sha256"]


def check(doc):
    manifest, archive = workload()
    cases = [x for x in manifest["cases"] if x["id"] != SKIP]
    require(doc["archive_sha256"] == archive and doc["plan"] == manifest["database_sha256"], "Qt inputs")
    require(doc["program"] == reference() and doc["plugin"] == quick.digest(HERE / "self.cc"),
            "compiler or plugin")
    require(doc["arch"] == "x86_64" and doc["interval_ns"] == 1000000 and doc["pch"] is False, "host")
    require(1 <= doc["rounds"] <= 20 and [u["name"] for u in doc["units"]] == [c["id"] for c in cases],
            "cases or repetitions")
    total = Counter()
    for unit, case in zip(doc["units"], cases):
        require(unit["object_sha256"] == case["object_sha256"] and len(unit["runs"]) == doc["rounds"],
                "different object or runs")
        counts = Counter(unit["counts"])
        require(all(name and "/" not in name and isinstance(n, int) and n > 0 for name, n in counts.items()),
                "symbol names or counts")
        for r in unit["runs"]:
            require(100 <= r["n"] < 65536 and 0.18 <= r["n"]*doc["interval_ns"]/r["cpu_ns"] <= 1.1
                    and 0 <= r["outside"] <= 0.4*r["n"], "incomplete profile")
        require(counts.total() == sum(r["n"] for r in unit["runs"])
                and counts["[outside]"] == sum(r["outside"] for r in unit["runs"]), "sample count")
        total.update(counts)
    return total


def run(args, root):
    manifest, archive = workload()
    require(os.geteuid() != 0 and not args.output.exists(), "unprivileged run and new output required")
    require(args.archive and quick.digest(args.archive) == archive, "wrong archive")
    quick.unpack(args.archive, root)
    program = args.program.resolve(strict=True)
    require(quick.digest(program) == reference(), "expected the unmodified pre-BOLT frontend")
    env = dict(quick.environment(), COMPILER_PATH=str(program.parent))
    found = subprocess.check_output(["/usr/bin/g++", "-print-prog-name=cc1plus"], env=env, text=True).strip()
    require(program.samefile(found), "compiler resolution")
    plugin = sampler.build_plugin(args.work.resolve(strict=True), root)
    resolve = sampler.symbols(program)
    data = dict(arch=platform.machine(), program=quick.digest(program), archive_sha256=archive,
                plugin=quick.digest(HERE / "self.cc"), plan=manifest["database_sha256"],
                pch=False, interval_ns=1000000, rounds=args.rounds, units=[])
    obj = root / "sample.o"
    db = quick.BASE / "plans/real-gcc/compile_commands.json"
    for case, flags, source in quick.compiler_rows(manifest, db):
        if case["id"] == SKIP:
            continue
        source = source.replace(quick.ORIGINAL, str(root))
        cmd = ["/usr/bin/g++", *quick.rebase_flags(flags, root), "-c", source, "-o", str(obj)]
        counts = Counter()
        runs = []
        for i in range(args.rounds + 1):
            invocation = cmd if i == 0 else [*cmd, "-fplugin=" + str(plugin)]
            proc = subprocess.run(invocation, cwd=root / "real-gcc", env=env, capture_output=True, timeout=180)
            require(not proc.returncode and not proc.stdout, proc.stderr[:400])
            digest = quick.digest(obj)
            obj.unlink()
            require(digest == case["object_sha256"], case["id"] + " object")
            if i == 0:
                warnings = proc.stderr
                continue
            diagnostic, marker, block = proc.stderr.partition(SAMPLER)
            require(marker and diagnostic == warnings, case["id"] + " changed diagnostics")
            run = sampler.parse((marker + block).decode("ascii"), resolve)
            counts.update(run["counts"])
            runs.append(dict(n=run["n"], cpu_ns=run["cpu_ns"], outside=run["counts"]["[outside]"]))
        data["units"].append(dict(name=case["id"], object_sha256=digest, runs=runs, counts=dict(counts)))
        print(case["id"], counts.total(), flush=True)
    check(data)
    raw = (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()
    with args.output.open("xb") as f:
        f.write(gzip.compress(raw, mtime=0) if args.output.suffix == ".gz" else raw)
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--archive", type=Path)
    p.add_argument("--work", type=Path)
    p.add_argument("--program", type=Path)
    p.add_argument("--rounds", type=int, default=8, choices=range(1, 21))
    args = p.parse_args()
    if args.program or args.work or args.archive:
        require(args.program and args.work and args.archive, "need --program, --work and --archive")
        with tempfile.TemporaryDirectory() as td:
            data = run(args, Path(td).resolve())
    else:
        raw = args.output.read_bytes()
        data = json.loads(gzip.decompress(raw) if args.output.suffix == ".gz" else raw)
    total = check(data)
    print(total.total(), "samples")
    for name, n in total.most_common(19):
        print(f"{n:5} {n/total.total():6.2%} {name[:86]}")


if __name__ == "__main__":
    main()
