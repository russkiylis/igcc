#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare successive Debian packages and verify compiler, input and output hashes."""
from argparse import ArgumentParser
from pathlib import Path
import sys

import edge
import system

HERE = Path(__file__).resolve().parent
LOC = HERE.parent / "locations"
sys.path.insert(0, str(LOC))
from packages import check_backtrace, check_installed, check_speed, load, require, run_diagnostics


def compilers(directory, name):
    lines = (directory / (name + ".sha256")).read_text().splitlines()
    return {s[66:]: s[:64] for s in lines[:2]}


def package(directory, candidate, parent, parent_dir, timing_only=False):
    versions = {"pilot": "0.4.0", parent: "0.4.1~" + parent, candidate: "0.4.1~" + candidate}
    hashes = check_speed(directory, versions, {"pilot": LOC / "full", parent: parent_dir})
    if timing_only:
        return
    baseline = load(HERE / "data/amd64/exp3-edges-60.json")
    edge.check(baseline, compilers(LOC / "full", "exp3"))
    data = load(directory / "edge.json")
    edge.check(data, compilers(directory, candidate))
    require(data["rows"] == baseline["rows"] and all(data["compilers"][exe][0] == pair[0]
            for exe, pair in baseline["compilers"].items()), "different GCC or option cases")
    from evidence import check_diagnostics
    check_diagnostics(load(directory / "diagnostics.json"), hashes[parent], candidate, hashes[candidate])
    if candidate in ("exp5", "exp6"):
        system_data = load(directory / "system.json")
        system.check(system_data, data["compilers"])
        pre = load(HERE / "data/amd64/ix-system.json")
        require(pre["rows"] == {k: v for k, v in system_data["rows"].items() if k.startswith("cc/")},
                "different pre- and post-BOLT header results")
        check_installed(directory, hashes, candidate)
    else:
        check_backtrace(directory, hashes, candidate)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--run-diagnostics", type=Path, metavar="FRONTENDS")
    p.add_argument("--directory", type=Path)
    p.add_argument("--version", choices=["exp4", "exp5", "exp6"], default="exp4")
    p.add_argument("--timing-only", action="store_true")
    args = p.parse_args()
    directory = args.directory or HERE / {"exp4": "full", "exp5": "x86", "exp6": "visibility"}[args.version]
    parent, folder = ("exp5", HERE / "x86") if args.version == "exp6" else ("exp3", LOC / "full")
    if args.run_diagnostics:
        run_diagnostics(args.run_diagnostics, directory / "diagnostics.json", parent, args.version)
    else:
        package(directory, args.version, parent, folder, args.timing_only)
