#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate negative field predictions against the original lookup on a portable Qt subset."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import fields
from count import HERE, quick, require

SIGNAL = b"igcc-filter-v1 "
COLUMNS = "calls steps found misses skipped wrong eligible eligible_steps type_misses type_steps".split()


def parse(data):
    lines = data.splitlines(keepends=True)
    line, = [s for s in lines if s.startswith(SIGNAL)]
    values = [int(x) for x in line[len(SIGNAL):].split()]
    require(len(values) == len(COLUMNS), "unexpected columns")
    return dict(zip(COLUMNS, values)), b"".join(s for s in lines if s != line)


def load(path):
    return json.loads(path.read_text())


def check_build(control, other, variant):
    require(control["variant"] == "control" and other["variant"] == variant, "wrong compiler")
    require(control["cc1plus"] == control["base"]["build/gcc/cc1plus"]
            and other["cc1plus"] != control["cc1plus"], "compiler identity")
    for k in ("jobs", "manifest"):
        require(other[k] == control[k], k)
    require(all(other["base"][k] == v for k, v in control["base"].items()), "base mismatch")
    hashes = {"filter": quick.digest(HERE / "filter.patch")}
    if variant == "shadow":
        hashes["shadow"] = quick.digest(HERE / "shadow.patch")
    require(other["layers"] == hashes and other["patch"] == hashes[variant], "patch mismatch")


def validate(stats):
    require(set(stats) == set(COLUMNS) and all(type(n) is int and n >= 0 for n in stats.values()),
            "invalid counters")
    require(stats["wrong"] == 0, "predicted absent field was found")
    require(stats["found"] + stats["misses"] <= stats["calls"], "hit count")
    for key, subset, proposed, typed in (("calls", "eligible", "misses", "type_misses"),
                                         ("steps", "eligible_steps", "skipped", "type_steps")):
        require(stats[typed] <= stats[proposed] <= stats[subset] <= stats[key],
                "inconsistent prediction counts")
    require(12 * stats["misses"] <= stats["skipped"] and 12 * stats["type_misses"] <= stats["type_steps"],
            "too few visits for misses")


def verify(data):
    original, earlier = load(HERE / "result.json"), load(HERE / "fields.json")
    fields.verify(earlier, original)
    require(data["control"] == original["builds"]["control"], "wrong reference build")
    check_build(data["control"], data["shadow"], "shadow")
    require(data["archive_sha256"] == load(quick.BASE / "quick.json")["archive_sha256"], "not the Qt archive")
    require(data["rows"].keys() == earlier["rows"].keys(), "different cases")
    for name, row in data["rows"].items():
        baseline = earlier["rows"][name]
        require(row["control"] == row["shadow"] == baseline["control"], "changed object")
        validate(row["counters"])
        for key in ("calls", "steps", "found"):
            require(row["counters"][key] == sum(bucket[key] for bucket in baseline["counters"]),
                    "independent counter mismatch " + name + " " + key)
    totals = {k: sum(r["counters"][k] for r in data["rows"].values()) for k in COLUMNS}
    validate(totals)
    return totals


def run(args):
    manifest = load(quick.LIST)
    folder = args.run.resolve(strict=True)
    data = dict(archive_sha256=quick.digest(args.archive), rows={})
    require(not args.result.exists(), "output exists")
    for name in ("control", "shadow"):
        data[name] = load(folder / name / "verified.json")
        require(data[name]["cc1plus"] == quick.digest(folder / name / "cc1plus"), name)
    check_build(data["control"], data["shadow"], "shadow")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td).resolve()
        quick.unpack(args.archive, root)
        obj = root / "test.o"
        db = quick.BASE / "plans/real-gcc/compile_commands.json"
        for case, flags, source in quick.compiler_rows(manifest, db):
            row = data["rows"][case["id"]] = {}
            source = source.replace(quick.ORIGINAL, str(root))
            flags = quick.rebase_flags(flags, root)
            for name in ("control", "shadow"):
                cmd = ["/usr/bin/g++", "-B" + str(folder / name) + "/", *flags, "-c", source, "-o", str(obj)]
                proc = subprocess.run(cmd, cwd=root / "real-gcc", capture_output=True,
                                      env=dict(quick.environment(), IGCC_FILTER_STATS="1"))
                require(proc.returncode == 0, proc.stderr[-950:])
                row[name] = quick.digest(obj)
                obj.unlink()
                if name == "control":
                    warnings = proc.stderr
                else:
                    counters, actual = parse(proc.stderr)
                    row["counters"] = counters
                    require(warnings == actual, "changed diagnostics")
                    print(case["id"], counters["skipped"], counters["wrong"], flush=True)
    with args.result.open("x") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("result", type=Path)
    ap.add_argument("--run", type=Path)
    ap.add_argument("--archive", type=Path)
    args = ap.parse_args()
    if args.run:
        require(args.archive, "missing --archive")
        run(args)
    print(verify(load(args.result)))
