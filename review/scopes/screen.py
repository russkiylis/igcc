#!/usr/bin/env python3
"""Decide whether an isolated optimization merits a longer experiment.

This is a triage heuristic, not a test of statistical significance. Input files
are written by timing.py, never by the implementation being timed.
"""
from argparse import ArgumentParser, REMAINDER
import json
import math
from pathlib import Path
import re
import statistics
import subprocess

from verify import check_measurements, PROJECTS, require


def paired(rows, labels, metric, first=None):
    """Give each (project, mode) equal weight, even when runtimes differ."""
    a, b = labels
    ratios = []
    for row in rows:
        times = [s[b][metric]/s[a][metric] for s in row["samples"]
                 if first is None or s["order"][0] == first]
        ratios.append(statistics.median(times))
    return statistics.geometric_mean(ratios)


def stats(data, expected, *, calibration=False, inputs=None, expected_stderr=None):
    labels = data["labels"]
    require(len(labels) == 2 and all(re.fullmatch("[0-9a-f]{64}", h)
                                    for h in data["frontends"].values()), "compiler identity")
    check_measurements(data, *labels, calibration=calibration, inputs=inputs, expected_stderr=expected_stderr)
    require(data["rounds"] >= 4, "need at least two pairs in each order")
    rows = [r for r in data["trials"] if r["role"] == "project"]
    require(expected and {(r["name"], r["mode"]) for r in rows} == expected,
            "project inventory, specify the intended cases and modes in advance")
    return dict(wall=paired(rows, labels, "wall_ms"), cpu=paired(rows, labels, "cpu_ms"),
                rss=paired(rows, labels, "peak_kib"),
                ab=paired(rows, labels, "wall_ms", labels[0]),
                ba=paired(rows, labels, "wall_ms", labels[1]),
                wins=sum(r["stats"]["wall_ms"]["wins"] for r in rows),
                runs=len(rows)*data["rounds"],
                slower=[r["name"]+"/"+r["mode"] for r in rows
                        if r["stats"]["wall_ms"]["paired"] >= 1])


def fingerprint(data):
    return {(r["name"], r["mode"]): (r["sha256"], r["flags"], r["options"], r["outputs"])
            for r in data["trials"] if r["role"] == "project"}


def screen(data, expected, *, reference=None, minimum=0.01, inputs=None, expected_stderr=None):
    """Apply the same independently supplied input and diagnostic checks to both series."""
    require(math.isfinite(minimum) and 0 <= minimum < 1, "minimum saving")
    current = stats(data, expected, inputs=inputs, expected_stderr=expected_stderr)
    floor = minimum
    noise = None
    if reference is not None:
        noise = stats(reference, expected, calibration=True, inputs=inputs, expected_stderr=expected_stderr)
        require(data["frontends"][data["labels"][0]] ==
                reference["frontends"][reference["labels"][0]], "different A/A control")
        require(fingerprint(data) == fingerprint(reference)
                and all(data[k] == reference[k] for k in ("driver_sha256", "machine", "kernel", "cpus")),
                "different A/A corpus or host")
        floor = max(floor, abs(1-noise["wall"]), abs(1-noise["cpu"]))
    issues = []
    if current["wall"] >= 1-floor:
        issues.append("wall saving does not clear the screening threshold")
    if current["cpu"] >= 1:
        issues.append("no CPU saving")
    if current["ab"] >= 1 or current["ba"] >= 1:
        issues.append("one launch order does not improve")
    if 2*current["wins"] <= current["runs"]:
        issues.append("no majority of faster pairs")
    return dict(advance=not issues, issues=issues, minimum_saving=floor,
                metrics=current, calibration=noise)


def main(args=None):
    p = ArgumentParser(description=__doc__)
    p.add_argument("series", type=Path)
    p.add_argument("--aa", type=Path, help="optional repeated run of the exact same baseline twice")
    p.add_argument("--minimum-percent", type=float, default=1.0, help="practical threshold, default 1")
    p.add_argument("--case", action="append", help="expected real project, repeatable (default all four)")
    p.add_argument("--mode", action="append", help="expected compilation mode, repeatable (default syntax)")
    p.add_argument("--then", nargs=REMAINDER, metavar="CMD",
                   help="only run this command if the candidate advances")
    opt = p.parse_args(args)
    if opt.then == []:
        p.error("missing command after --then")
    expected = {(n, m) for n in opt.case or PROJECTS for m in opt.mode or ["syntax"]}
    result = screen(json.loads(opt.series.read_text()), expected,
                    reference=json.loads(opt.aa.read_text()) if opt.aa else None,
                    minimum=opt.minimum_percent/100)
    print(json.dumps(result, indent=2), flush=True)
    if not result["advance"]:
        return 3
    return subprocess.run(opt.then, check=False).returncode if opt.then else 0


if __name__ == "__main__":
    raise SystemExit(main())
