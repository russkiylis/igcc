#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Profile the exact pre-strip 16.2 compiler during an independent replay of Qt commands."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import platform
from subprocess import run
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"review/profiles"))
sys.path.insert(0, str(ROOT/"bench/github"))
import self as sampler
import quick
from quick import require

PREFIX = Path("/usr/lib/igcc/toolchains/16")
PLUGIN = ROOT/"review/profiles/self.cc"
SKIP = "resources"
MARKER = b"igcc-self "


def reference(report):
    data = json.loads(report.read_text())
    manifest = json.loads(quick.LIST.read_text())
    summary = quick.summarize(manifest, data)
    require(summary["matches"] == summary["diagnostics"] == len(manifest["cases"]), "Qt baseline")
    trial = next(row for row in data["runs"] if row["side"] == "candidate")
    objects = {r["id"]: r["object_sha256"] for r in trial["samples"] if r["id"] != SKIP}
    return manifest, objects, data["drivers"]["candidate"]["cc1plus_sha256"], data["archive_sha256"]


def verify(doc, report, screen):
    manifest, objects, compiler, archive = reference(report)
    known = json.loads(screen.read_text())
    require(doc["program"] == known["tools"]["native"]["cc1plus"] and doc["package"] == compiler
            and doc["version"] == known["version"] == "16.2.0", "compiler identity")
    require(doc["plugin"] == quick.digest(PLUGIN) and doc["archive_sha256"] == archive
            and doc["cases_sha256"] == quick.digest(quick.LIST), "profile inputs")
    require(doc["arch"] == known["target"].split("-")[0] and doc["interval_ns"] == 1000000
            and doc["pch"] is False and 2 <= doc["rounds"] <= 20, "profile settings")
    require([u["name"] for u in doc["units"]] == list(objects), "unexpected sample")
    totals = Counter()
    for unit in doc["units"]:
        require(unit["object"] == objects[unit["name"]] and len(unit["runs"]) == doc["rounds"], "object")
        counts = Counter(unit["counts"])
        require(all(k and "/" not in k and type(n) is int and n > 0 for k, n in counts.items()), "symbol")
        for r in unit["runs"]:
            require(100 <= r["n"] < 65536 and 0.18 <= r["n"]*doc["interval_ns"]/r["cpu_ns"] <= 1.10
                    and 0 <= r["outside"] <= 0.4*r["n"], (unit["name"], r))
        require(counts.total() == sum(r["n"] for r in unit["runs"]) and
                counts["[outside]"] == sum(r["outside"] for r in unit["runs"]), "profile totals")
        totals.update(counts)
    return totals


def profile(args, root):
    manifest, objects, compiler, archive = reference(args.report)
    require(quick.digest(args.archive) == archive and os.geteuid() != 0, "wrong input or account")
    program = args.program.resolve(strict=True)
    require(program.name == "cc1plus" and quick.digest(program) ==
            json.loads(args.screen.read_text())["tools"]["native"]["cc1plus"], "unknown compiler")
    env = quick.environment() | {"IGCC_PIPE": "0"}
    stripped = root/"copy"
    run(["strip", "-o", stripped, program], env=env, check=True)
    require(quick.digest(stripped) == compiler, "stripping must reproduce installed cc1plus")
    stripped.unlink()
    quick.unpack(args.archive, root)
    plugin = root/"igcc-sample.so"
    tool = PREFIX/"bin/g++"
    flags = ["-B"+str(program.parent)+"/"]

    def output(*params):
        return run([tool, *params], text=True, capture_output=True, check=True, env=env).stdout.strip()

    require(output("-dumpfullversion") == "16.2.0"
            and program.samefile(output(*flags, "-print-prog-name=cc1plus")), "driver")
    inc = Path(output("-print-file-name=plugin"))/"include"
    run([tool, "-std=c++17", "-O2", "-shared", "-fPIC", "-fno-rtti", "-I"+str(inc), PLUGIN,
         "-o", plugin], check=True, env=env)
    resolve = sampler.symbols(program)
    doc = dict(version="16.2.0", arch=platform.machine(), program=quick.digest(program),
               package=compiler, archive_sha256=archive, cases_sha256=quick.digest(quick.LIST),
               plugin=quick.digest(PLUGIN), pch=False, interval_ns=1000000, rounds=args.rounds, units=[])
    obj = root/"sample.o"
    db = quick.BASE/"plans/real-gcc/compile_commands.json"
    for case, options, source in quick.compiler_rows(manifest, db):
        key = case["id"]
        if key == SKIP:
            continue
        cmd = [tool, *flags, *quick.rebase_flags(options, root), "-c",
               source.replace(quick.ORIGINAL, str(root)), "-o", obj]
        counts = Counter()
        runs = []
        for round_id in range(args.rounds+1):
            params = [*cmd, "-fplugin="+str(plugin)] if round_id else cmd
            proc = run(params, cwd=root/"real-gcc", env=env, capture_output=True, timeout=180)
            require(not proc.returncode and not proc.stdout, proc.stderr[-550:])
            require(quick.digest(obj) == objects[key], (key, "object changed"))
            obj.unlink()
            if not round_id:
                warnings = proc.stderr
                continue
            diagnostic, marker, data = proc.stderr.partition(MARKER)
            require(marker and diagnostic == warnings, (key, "diagnostics", proc.stderr[:150]))
            row = sampler.parse((marker+data).decode("ascii"), resolve)
            counts.update(row["counts"])
            runs.append(dict(n=row["n"], cpu_ns=row["cpu_ns"], outside=row["counts"]["[outside]"]))
        print(key, counts.total(), "samples", flush=True)
        doc["units"].append(dict(name=key, object=objects[key], runs=runs, counts=dict(counts)))
    return doc


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--report", type=Path, required=True, help="timed Qt replay with matching GNU 16.2")
    p.add_argument("--screen", type=Path, required=True, help="four-way 16.2 screen with pre-strip hashes")
    p.add_argument("--program", type=Path, help="pre-strip cc1plus, omit to check a recorded run")
    p.add_argument("--archive", type=Path)
    p.add_argument("--rounds", type=int, default=6, choices=range(2, 21))
    a = p.parse_args()
    if a.program:
        if not a.archive or a.output.exists():
            p.error("use the validated Qt input archive and a new output")
        with TemporaryDirectory() as temp:
            doc = profile(a, Path(temp))
        totals = verify(doc, a.report, a.screen)
        with a.output.open("xb") as f:
            f.write(gzip.compress((json.dumps(doc, sort_keys=True, separators=(",", ":"))+"\n").encode(), mtime=0))
    else:
        totals = verify(json.loads(gzip.decompress(a.output.read_bytes())), a.report, a.screen)
    print(totals.total(), "samples", len(totals), "buckets")
    for name, count in totals.most_common(18):
        print(f"{count/totals.total():6.2%}", name[:100])
