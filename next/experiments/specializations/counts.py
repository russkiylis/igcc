#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Count template or name lookup operations outside of the paired Qt speed test."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from subprocess import run
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/"bench/github"))
import quick

require = quick.require
FIELDS = {
    "specializations": "probes different_template same_arguments matches constraint_checks pairs identical_pairs lookups hits".split(),
    "lookup": "qualified direct_q hits_q unqualified direct_u hits_u resume_u".split(),
}
SIGNATURE = {"specializations": rb"(?m)^igcc-spec(?: [0-9]+){9}\n",
             "lookup": rb"(?m)^igcc-namespace(?: [0-9]+){7}\n"}


def reference(report):
    manifest = json.loads(quick.LIST.read_text())
    result = json.loads(report.read_text())
    times = quick.summarize(manifest, result)
    require(times["matches"] == times["diagnostics"] == len(manifest["cases"]), "objects or diagnostics differ")
    require(result["drivers"]["base"]["cc1plus_sha256"] != result["drivers"]["candidate"]["cc1plus_sha256"],
            "same compiler twice")
    return manifest, result, {row["id"]: row for row in result["runs"][0]["samples"]}


def collect(args, scratch):
    manifest, result, expected = reference(args.timing)
    require(quick.digest(args.archive) == result["archive_sha256"] and os.geteuid() != 0, "archive/account")
    quick.unpack(args.archive, scratch)
    signature = SIGNATURE[args.experiment]
    exe = args.compiler.absolute()
    env = quick.environment()
    program = run([exe, "-print-prog-name=cc1plus"], check=True,
                  capture_output=True, text=True, env=env).stdout.strip()
    out = dict(experiment=args.experiment, compiler=quick.digest(Path(program)), workload=quick.digest(args.archive),
               timing=quick.digest(args.timing), units={})
    for case, opts, source in quick.compiler_rows(manifest, quick.BASE/"plans/real-gcc/compile_commands.json"):
        key = case["id"]
        obj = scratch/"unit.o"
        src = source.replace(quick.ORIGINAL, str(scratch))
        proc = run([exe, *quick.rebase_flags(opts, scratch), "-c", src, "-o", obj],
                   env=env, cwd=scratch/"real-gcc", capture_output=True, timeout=300)
        require(proc.returncode == 0, proc.stderr[-600:])
        lines = re.findall(signature, proc.stderr)
        require(len(lines) == 1, proc.stderr[-300:])
        diag = sha256(re.sub(signature, b"", proc.stderr)).hexdigest()
        require(quick.digest(obj) == expected[key]["object_sha256"] and
                diag == expected[key]["stderr_sha256"], (key, "instrumentation changed output"))
        out["units"][key] = dict(zip(FIELDS[args.experiment], map(int, lines[0].split()[1:]), strict=True))
        obj.unlink()
    return out


def verify(out, timing, experiment):
    require(out["experiment"] == experiment, "wrong trial")
    _, result, expected = reference(timing)
    require(out["timing"] == quick.digest(timing) and out["workload"] == result["archive_sha256"]
            and set(out["units"]) == set(expected), "wrong timing or sample")
    require(re.fullmatch("[a-f0-9]{64}", out["compiler"]) and
            all(out["compiler"] != v["cc1plus_sha256"] for v in result["drivers"].values()), "counter build")
    total = Counter()
    for row in out["units"].values():
        require(set(row) == set(FIELDS[experiment]) and all(type(n) is int and n >= 0 for n in row.values()), row)
        if experiment == "lookup":
            require(row["hits_q"] <= row["direct_q"] <= row["qualified"] and
                    row["hits_u"] + row["resume_u"] <= row["direct_u"] <= row["unqualified"], row)
            total.update(row)
            continue
        comparable = row["probes"] - row["different_template"]
        require(0 <= row["matches"] <= comparable and row["same_arguments"] <= comparable and
                row["constraint_checks"] <= comparable and row["hits"] <= row["lookups"]
                and row["identical_pairs"] <= row["pairs"], row)
        total.update(row)
    if experiment == "lookup":
        require(total["qualified"] and total["unqualified"], "missing searches")
    else:
        require(total["probes"] and total["lookups"] and total["pairs"], "no counters")
    print(json.dumps(total, sort_keys=True))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("timing", type=Path)
    parser.add_argument("--experiment", choices=FIELDS, default="specializations")
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--compiler", type=Path)
    args = parser.parse_args()
    if args.archive and args.compiler and not args.output.exists():
        with TemporaryDirectory() as tmp:
            data = collect(args, Path(tmp))
        verify(data, args.timing, args.experiment)
        with args.output.open("x") as f:
            f.write(json.dumps(data, sort_keys=True, indent=2)+"\n")
    elif args.archive or args.compiler:
        parser.error("supply a new output, the captured source archive and the counting compiler")
    else:
        verify(json.loads(args.output.read_text()), args.timing, args.experiment)
