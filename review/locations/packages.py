#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the post-BOLT timing runs against the saved release and exp1 inputs."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import tempfile

import diagnostics
import re
import sys

from probe import HERE, load, require

sys.path.insert(0, str(HERE.parent / "backtrace"))
import verify_stages

REF = HERE.parent / "backtrace/data/exp1/amd64"
PILOT = HERE.parents[1] / "releases/0.4.0/amd64"
VERSIONS = {"pilot": "0.4.0", "exp1": "0.4.1~exp1", "exp3": "0.4.1~exp3"}


def records(directory, versions=VERSIONS, previous=None):
    frontends = {}
    for name, version in versions.items():
        evidence = (previous or {}).get(name, directory)
        lines = (evidence / (name + ".sha256")).read_text().splitlines()
        package = "igcc_" + version + "_amd64.deb"
        require([s[66:] for s in lines] == ["cc1", "cc1plus", package] and
                all(re.fullmatch("[0-9a-f]{64}  .+", s) for s in lines), "checksums")
        info = {"pilot": PILOT, "exp1": REF}.get(name, evidence)
        contents = (info / "build-info").read_text().splitlines()
        require(contents[0] == "igcc " + version and all(s in contents for s in lines[:2]),
                "wrong package data")
        require(all(f"{exe}: PGO + ThinLTO + BOLT" in contents for exe in ("cc1", "cc1plus")),
                "wrong compiler build")
        if name == "pilot":
            require(lines[-1][:64] == "23f9d20d8f3dec5b6886e0038756d7845fc1a07a5883fc9f8e4fe91c0a27ff45",
                    "pilot package")
        else:
            require(lines[-1] == (info / (package + ".sha256")).read_text().strip(), "package digest")
        frontends[name] = lines[1][:64]
    require(len(set(frontends.values())) == 3, "repeated compiler")
    return frontends


def check_speed(directory, versions=VERSIONS, previous=None):
    from check_filter import check_frontends
    digests = records(directory, versions, previous)
    _, parent, candidate = digests
    stock = load(PILOT.parent / "github/quick.json")["drivers"]["base"]
    filename = "qt.json" if parent == "exp1" else f"qt-{parent}.json"
    for baseline, filename in ((parent, filename), ("pilot", "qt-pilot.json"), ("g++", "qt-gcc.json")):
        qt = load(directory / filename)
        info = []
        for side, variant in (("base", baseline), ("candidate", candidate)):
            if variant == "g++":
                require(qt["drivers"][side] == stock, "different stock GCC")
                info.append(dict(variant=variant, cc1plus=stock["cc1plus_sha256"]))
                continue
            path = "/work/study050b/packages/frontends/" + variant
            wrapper = f'#!/bin/bash\nexport COMPILER_PATH={path}\nexec /usr/bin/g++ "$@"\n'
            require(qt["drivers"][side]["driver_sha256"] == sha256(wrapper.encode()).hexdigest(),
                    "wrong Qt wrapper")
            info.append(dict(variant=variant, cc1plus=digests[variant]))
        result = check_frontends(*info, qt)
        before, after = result["median_seconds"]
        wins = sum(x < y for x, y in zip(result["seconds"]["candidate"], result["seconds"]["base"]))
        print(f"Qt vs {baseline}: {before:.4f}s -> {after:.4f}s ({after/before-1:+.3%}), {wins}/4")
    speed = load(directory / "speed.json")
    reference = load(REF / "speed.json")
    require(speed["driver_sha256"] == reference["driver_sha256"], "different driver")
    for old, new in zip(reference["units"], speed["units"], strict=True):
        require(all(old[k] == new[k] for k in ("name", "flags", "sha256", "role", "bytes", "mode")),
                "changed test input or options")
    verify_stages.verify_timing(directory, "speed.json", digests, 6)
    return digests


def check_backtrace(directory, sums, candidate):
    stack = verify_stages.check_stage(load(directory / "stack.json"), "stripped",
                                      load(PILOT / "backtrace040.json"))
    require(stack["cc1plus_sha256"] == sums[candidate], "unrelated stack")
    verify_stages.check_logger(load(directory / "logger.json"),
                               load(PILOT / "backtrace040.json")["candidate"], stack, "amd64")


def check_installed(directory, sums, candidate="exp3"):
    check_backtrace(directory, sums, candidate)
    report = load(directory / "differential.json")
    reference = load(REF / "differential.json")
    require(report == dict(reference, candidate="installed") and
            report["cases_sha256"] == verify_stages.LONG and not report["differences"]
            and not report["upstream_crashes"], "differential result")
    log = (directory / "integration.log").read_text()
    require("--installed" in log and "Ran 33 tests in " in log and log.count(" ... ok") == 33
            and "test_path_shims) ... ok" in log and log.rstrip().endswith("OK"), "integration")
    print("Installed driver: 33 integration tests and 3000 differential cases. Named stack verified.")


def run_diagnostics(frontends, output, parent="exp1", candidate="exp3"):
    paths = [frontends.resolve() / name for name in (parent, candidate)]
    builds = {name: diagnostics.quick.digest(src / "cc1plus")
              for name, src in zip(("control", candidate), paths)}
    rows = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        (root / "ranges.h").write_text(diagnostics.HEADER)
        for mode in range(3):
            for pch in (False, True):
                key = f"{mode}-" + ("pch" if pch else "plain")
                base, actual = [diagnostics.exercise(src, mode, pch, root) for src in paths]
                require(base == actual, (key, [n for n in base if base[n] != actual[n]]))
                rows[key] = base
    data = dict(builds=builds, rows=rows, test=diagnostics.quick.digest(HERE / "diagnostics.py"))
    with output.open("x") as file:
        json.dump(data, file, indent=2)
        file.write("\n")
    print(sum(map(len, rows.values())), "matching diagnostic cases")


if __name__ == "__main__":
    from evidence import check_diagnostics
    p = ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path, nargs="?", default=HERE / "full")
    p.add_argument("--run-diagnostics", type=Path, metavar="FRONTENDS",
                   help="compare the two unpacked C++ compilers before offline verification")
    args = p.parse_args()
    diag = args.directory / "diagnostics.json"
    if args.run_diagnostics:
        run_diagnostics(args.run_diagnostics, diag)
    sums = check_speed(args.directory)
    check_installed(args.directory, sums)
    check_diagnostics(load(diag), sums["exp1"], "exp3", sums["exp3"])
