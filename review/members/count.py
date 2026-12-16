#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare stock, control and instrumented outputs. No timings from instrumented compilers."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "bench/github"))
import quick

SIGNAL = b"igcc-members-v1 "
KEYS = ("direct direct_sorted other_sorted ordered hits first last inner probes hit_probes before "
        "after hints hint_eligible hint_baseline repeat_gap slots slot_probes slot_big slot_big_probes "
        "linear fields field_steps").split()
require = quick.require


def parse(data):
    lines = data.splitlines(keepends=True)
    line, = [s for s in lines if s.startswith(SIGNAL)]
    fields = line[len(SIGNAL):].decode().split()
    require([f.split("=")[0] for f in fields] == KEYS, "unexpected report")
    counters = {k: int(v) for k, v in (s.split("=") for s in fields)}
    return counters, b"".join(s for s in lines if s != line)


def check(c):
    require(set(c) == set(KEYS) and all(type(n) is int and n >= 0 for n in c.values()), "fields")
    require(c["direct_sorted"] <= c["direct"], "direct count")
    require(c["direct_sorted"] + c["other_sorted"] == c["ordered"], "binary search count")
    require(c["ordered"] == sum(c[k] for k in ("hits", "before", "after", "inner")), "outcomes")
    require(c["hints"] <= c["hint_eligible"] <= c["ordered"], "eligible")
    require(c["hints"] <= c["hits"] <= c["hit_probes"] <= c["probes"], "hits")
    require(c["hints"] <= c["hint_baseline"] <= c["hit_probes"], "hint probes")
    require(c["repeat_gap"] <= c["ordered"] - c["hits"], "miss positions")
    require(c["first"] <= c["hits"] and c["last"] <= c["hits"], "extreme hits")
    require(c["slot_big"] <= c["slots"] and c["slot_big_probes"] <= c["slot_probes"], "slots")


def verify(record):
    manifest = json.loads(quick.LIST.read_text())
    require(record["plan"] == manifest["database_sha256"], "different plan")
    info = record["builds"]
    require(info["control"]["base"] == info["counts"]["base"], "different inputs")
    require(info["counts"]["patch"] == quick.digest(HERE / "counts.patch"), "different patch")
    require(info["control"]["cc1plus"] == info["control"]["base"]["build/gcc/cc1plus"]
            != info["counts"]["cc1plus"], "compiler identity")
    rows = record["rows"]
    require(set(rows) == {c["id"] for c in manifest["cases"]}, "case selection")
    for case in manifest["cases"]:
        row = rows[case["id"]]
        require(row["control"] == row["counts"] and re.fullmatch("[0-9a-f]{64}", row["control"]),
                "changed object")
        require(row["control"] == case["object_sha256"], "stock differs " + case["id"])
        check(row["counters"])
    total = {k: sum(r["counters"][k] for r in rows.values()) for k in KEYS}
    check(total)
    return total


def run(folder, out, variant="counts", parser=parse, validator=check):
    root = Path(quick.ORIGINAL)
    manifest = json.loads(quick.LIST.read_text())
    require(not out.exists(), out)
    builds = {}
    for kind in ("control", variant):
        src = folder / kind
        info = json.loads((src / "verified.json").read_text())
        require(info["variant"] == kind and info["cc1plus"] == quick.digest(src / "cc1plus"), kind)
        builds[kind] = info
    results = dict(plan=manifest["database_sha256"], builds=builds, rows={})
    db = root / "real-gcc" / "compile_commands.json"
    with tempfile.TemporaryDirectory() as tmp:
        obj = Path(tmp, "sample.o")
        for case, flags, source in quick.compiler_rows(manifest, db):
            row = results["rows"][case["id"]] = {}
            for kind in ("control", variant):
                cmd = ["/usr/bin/g++", "-B" + str(folder / kind) + "/", *flags, "-c", source, "-o", str(obj)]
                proc = subprocess.run(cmd, cwd=root / "real-gcc", capture_output=True,
                                      env=dict(quick.environment(), IGCC_MEMBER_COUNTS="1", IGCC_FIELD_COUNTS="1"))
                if proc.returncode:
                    raise ValueError(proc.stderr[-1100:])
                row[kind] = quick.digest(obj)
                obj.unlink()
                if kind == "control":
                    baseline = proc.stderr
                else:
                    row["counters"], stderr = parser(proc.stderr)
                    validator(row["counters"])
                    require(baseline == stderr and row["control"] == row[variant], "observable change")
            print(case["id"], variant, "ok", flush=True)
    with out.open("x") as f:
        json.dump(results, f, sort_keys=True, indent=2)
        f.write("\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file", type=Path)
    ap.add_argument("--run", type=Path)
    args = ap.parse_args()
    if args.run:
        run(args.run.resolve(), args.file)
    print(verify(json.loads(args.file.read_text())))
