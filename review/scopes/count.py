#!/usr/bin/env python3
"""Collect counts on a real GCC compiler built with counts.patch. Never time this build."""
from argparse import ArgumentParser
import json
from pathlib import Path
import subprocess
import tempfile

from corpus import HERE, select, sha


def parse(text):
    marker = "igcc-scope-v1 "
    records = [x[len(marker):] for x in text.splitlines() if x.startswith(marker)]
    if len(records) != 1:
        raise ValueError(text[:600])
    counts = {k: int(v) for k, v in (word.split("=") for word in records[0].split())}
    if counts["total_saved"] != sum(counts[k + "_hits"] for k in ("namespace", "local", "class")):
        raise ValueError("inconsistent counters")
    return counts


def run(top, meter, dest, cases, qt):
    compiler = meter.resolve(strict=True)
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "IGCC_SCOPE_COUNTS": "1",
           "COMPILER_PATH": str(compiler), "SOURCE_DATE_EPOCH": "1760000000"}
    query = subprocess.check_output(["g++-14", "-print-prog-name=cc1plus"], text=True, env=env)
    if not (compiler / "cc1plus").samefile(query.strip()):
        raise ValueError("Wrong measured frontend")
    data = dict(cc1plus=sha(compiler / "cc1plus"), patch=sha(HERE / "counts.patch"),
                stage="-fsyntax-only", units=[])
    with tempfile.TemporaryDirectory() as d:
        inputs = select(top, Path(d), qt=qt, cases=cases)
        for unit in inputs:
            args = ["g++-14", *unit.flags, "-fsyntax-only", unit.source]
            res = subprocess.run(args, env=env, cwd=d, text=True, capture_output=True, timeout=180)
            if res.returncode:
                raise ValueError(res.stderr[:1200])
            counts = parse(res.stderr)
            detail = unit.details()
            detail["flags"] = [f.replace(str(top), "$TOP") for f in detail["flags"]]
            data["units"].append(dict(**detail, counts=counts))
            print(unit.name, counts["pushes"], counts["namespace_names"], counts["namespace_hits"],
                  counts["total_saved"], counts["namespace_shadows"], counts["after_namespace"],
                  flush=True)
            dest.write_text(json.dumps(data, indent=2)+"\n")
            if any(counts[k] for k in ("namespace_hits", "namespace_shadows", "after_namespace")):
                raise ValueError(f"{unit.name}: the proposed shortcut would skip work")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("top", type=Path)
    p.add_argument("meter", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--case", action="append")
    p.add_argument("--qt", action="store_true")
    a = p.parse_args()
    run(a.top.resolve(), a.meter, a.output, a.case, a.qt)
