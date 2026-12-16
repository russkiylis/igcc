#!/usr/bin/env python3
"""Verify the extra Qt Core and full Qt measurements with their own target sets."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import check

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from igcc_bars import chart

ROOT = Path(__file__).resolve().parents[2] / "releases/0.4.0/github"
# Never extrapolate a Core-only measurement to the full Qt project.
STANDS = {"x86": ("Core", 358, 4), "arm": ("all", 8648, 4)}


def selected(base, label, plan, target, count):
    outputs = []
    rows = check.read(base / f"{label}.ninja_log").decode().splitlines()
    for row in rows[1:]:
        _, _, _, name, _ = row.split("\t")
        if name.endswith(".o"):
            outputs.append(name)
    check.require(len(outputs) == len(set(outputs)) == count, (label, len(outputs), count))
    check.require(set(outputs) <= plan.keys(), "output not in CMake plan")
    if target == "all":
        check.require(set(outputs) == plan.keys(), "partial build")
    return {k: plan[k] for k in outputs}


def generate(machine):
    root = ROOT / machine
    runs, plans = root / "runs", root / "plans"
    target, count, jobs = STANDS[machine]
    gnu, info = check.pair(plans, "real")
    result = dict(target=target, jobs=jobs, objects=count, plan=info["normalized_sha256"], compilers={})
    drivers = ["gcc", "igcc"]
    if (runs / "real-clang-build.time").exists():
        drivers.append("clang")
    expected = None
    warnings = {}
    for driver in drivers:
        label = "real-" + driver
        full = gnu if driver != "clang" else check.plan(plans, "real", driver)[0]
        subset = selected(runs, label, full, target, count)
        identity = {k: v[:2] for k, v in subset.items()}
        if expected is None:
            expected = identity
        check.require(identity == expected, "different target sets or sources")
        data = check.timing(runs, label, subset, jobs, target)
        log, warnings[driver] = check.diagnostics(runs, label)
        lang = Counter(v[0] for v in subset.values())
        check.require((lang["C"], lang["C++"]) == (log["c"], log["cxx"]), "wrong build output")
        flags = Counter()
        for _, _, args in subset.values():
            options = [f for f in args.split() if f.startswith("-O")]
            flags[options[-1] if options else "default"] += 1
        result["compilers"][driver] = dict(seconds=data["seconds"], flags=flags, log=log)
    for left, right in (("gcc", "igcc"), ("igcc", "gcc")):
        result[f"only_{left}_warnings"] = sum((warnings[left] - warnings[right]).values())
    return result


def figure(machine, data):
    values = [data["compilers"][driver]["seconds"] for driver in ("gcc", "igcc", "clang")
              if driver in data["compilers"]]
    label = {"x86": "Core i3 M 380", "arm": "ARM64 VM"}[machine]
    scope = {"Core": "Qt Core and dependencies only", "all": "Full configured Qt build"}[data["target"]]
    return chart(f"Qt 6.8.2   /   {label}",
                 f"Clean build   ·   Ninja -j{data['jobs']}   ·   mold   ·   Debug   ·   PCH, unity and ccache off",
                 [(scope, f"{data['objects']:,} objects", values)],
                 "One run per compiler. Times cover the selected Ninja target, including code generation and linking.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("machine", choices=STANDS)
    ap.add_argument("--write", action="store_true")
    opts = ap.parse_args()
    result = generate(opts.machine)
    path = ROOT / opts.machine / "summary.json"
    svg = path.with_name("qt.svg")
    image = figure(opts.machine, result)
    if opts.write:
        path.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
        svg.write_text(image)
    check.require(svg.read_text() == image, "stale build chart")
    check.require(json.loads(path.read_text()) == result, "stale measurement")
    print(opts.machine, result["target"], result["objects"],
          {k: v["seconds"] for k, v in result["compilers"].items()})
