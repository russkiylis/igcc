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
    "constraints": "calls present shallow single sparse".split(),
    "lookup": "qualified direct_q hits_q unqualified direct_u hits_u resume_u".split(),
}
SIGNATURE = {"constraints": rb"(?m)^igcc-map(?: [0-9]+){5}\n",
             "specializations": rb"(?m)^igcc-spec(?: [0-9]+){9}\n",
             "lookup": rb"(?m)^igcc-namespace(?: [0-9]+){7}\n"}

# The original Qt command is a negative control for C++20 constraints.
FIELDS["constraints17"] = FIELDS["constraints"]
SIGNATURE["constraints17"] = SIGNATURE["constraints"]


def reference(report, experiment):
    manifest = quick.workload(experiment == "constraints")
    result = json.loads(report.read_text())
    times = quick.summarize(manifest, result)
    require(times["matches"] == times["diagnostics"] == len(manifest["cases"]), "objects or diagnostics differ")
    require(result["drivers"]["base"]["cc1plus_sha256"] != result["drivers"]["candidate"]["cc1plus_sha256"],
            "same compiler twice")
    return manifest, result, {row["id"]: row for row in result["runs"][0]["samples"]}


def collect(args, scratch):
    manifest, result, expected = reference(args.timing, args.experiment)
    require(quick.digest(args.archive) == result["archive_sha256"] and os.geteuid() != 0, "archive/account")
    quick.unpack(args.archive, scratch)
    signature = SIGNATURE[args.experiment]
    exe = args.compiler.absolute()
    env = quick.environment()
    program = run([exe, "-print-prog-name=cc1plus"], check=True,
                  capture_output=True, text=True, env=env).stdout.strip()
    control = exe.parent.parent/"control"/"cxx"
    reference_program = run([control, "-print-prog-name=cc1plus"], check=True, capture_output=True,
                            text=True, env=env).stdout.strip()
    identity = result["drivers"]["base"]
    require(quick.digest(control) == identity["driver_sha256"] and
            quick.digest(Path(reference_program)) == identity["cc1plus_sha256"], "different control")
    out = dict(experiment=args.experiment, compiler=quick.digest(Path(program)), workload=quick.digest(args.archive),
               timing=quick.digest(args.timing), control=identity, diagnostics={}, units={})
    for case, opts, source in quick.compiler_rows(manifest, quick.BASE/"plans/real-gcc/compile_commands.json"):
        key = case["id"]
        obj = scratch/"unit.o"
        src = source.replace(quick.ORIGINAL, str(scratch))
        # Diagnostics may spell the absolute name of a temporary Qt header.
        # Rerun the timed control in this exact tree, without rewriting paths.
        flags = [*quick.rebase_flags(opts, scratch), "-c", src, "-o", obj]
        base = run([control, *flags], env=env, cwd=scratch/"real-gcc", capture_output=True, timeout=300)
        require(base.returncode == 0 and quick.digest(obj) == expected[key]["object_sha256"],
                (key, "control object differs from timed run"))
        obj.unlink()
        proc = run([exe, *flags], env=env, cwd=scratch/"real-gcc", capture_output=True, timeout=300)
        require(proc.returncode == 0, proc.stderr[-600:])
        lines = re.findall(signature, proc.stderr)
        require(len(lines) == 1, proc.stderr[-300:])
        diag = re.sub(signature, b"", proc.stderr)
        require(quick.digest(obj) == expected[key]["object_sha256"] and diag == base.stderr,
                (key, "instrumentation changed output"))
        out["diagnostics"][key] = [sha256(b).hexdigest() for b in (base.stderr, diag)]
        out["units"][key] = dict(zip(FIELDS[args.experiment], map(int, lines[0].split()[1:]), strict=True))
        obj.unlink()
    return out


def verify(out, timing, experiment):
    require(out["experiment"] == experiment, "wrong trial")
    _, result, expected = reference(timing, experiment)
    require(out["timing"] == quick.digest(timing) and out["workload"] == result["archive_sha256"]
            and set(out["units"]) == set(expected), "wrong timing or sample")
    require(re.fullmatch("[a-f0-9]{64}", out["compiler"]) and
            all(out["compiler"] != v["cc1plus_sha256"] for v in result["drivers"].values()), "counter build")
    hashes = out["diagnostics"]
    require(out["control"] == result["drivers"]["base"] and set(hashes) == set(expected)
            and all(isinstance(h, list) and len(h) == 2 and h[0] == h[1] and re.fullmatch("[a-f0-9]{64}", h[0])
                    for h in hashes.values()), "instrumentation changed diagnostics")
    total = Counter()
    for row in out["units"].values():
        require(set(row) == set(FIELDS[experiment]) and all(type(n) is int and n >= 0 for n in row.values()), row)
        if experiment in ("constraints", "constraints17"):
            require(row["sparse"] <= row["single"] <= row["shallow"] <= row["present"] <= row["calls"], row)
            total.update(row)
            continue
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
    if experiment == "constraints":
        require(total["calls"] and total["single"], "no one-level mappings")
    elif experiment == "constraints17":
        require(total["calls"] == 0, "GNU++17 also exercised the mapping path")
    elif experiment == "lookup":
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
