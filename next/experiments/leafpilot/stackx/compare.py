#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the standard Lua build experiment with a matched stackx compiler pair."""
from argparse import ArgumentParser
from pathlib import Path
from types import SimpleNamespace
import sys

import postlink as driver

kit = driver.kit

# Keep the archived workload, measurement and stock-control implementation.
# Only compiler selection depends on the extra backend members.
bench = kit.load("stackx_heap_compare", kit.HERE.parents[1] / "heap/defer/compare.py")


PILOT3_DRIVER = "bc6821114feb2a184ae2acd37dc1dedcf15bf55e6567ea654fe5340b1a6cf975"
PILOT3 = "5f60f6eaabf1899fbde0c39d7a2d21a497fc0e5c1772598edc4b41b834e761b2"


def released_pilot(path):
    """Accept either the installed driver or a copy extracted from the pilot3 deb."""
    cxx = path.resolve(strict=True)
    image = cxx.parents[1] / "libexec/cc1plus"
    kit.need(cxx.name == "ig++" and cxx.parent.name == "bin"
             and driver.digest(cxx) == PILOT3_DRIVER, "expected the pilot3 C++ driver")
    kit.need(list(image.parent.iterdir()) == [image] and not image.is_symlink()
             and driver.digest(image, elf=True) == PILOT3, "expected the pilot3 frontend")
    kit.need(driver.query(cxx, "-print-prog-name=cc1plus") == str(image)
             and driver.query(cxx, "-dumpfullversion") == "16.2.0", "different pilot compiler")
    return cxx


def select(a, *, matched=False, pilot3=None):
    kit.need(pilot3 is None or (a.tuned and not matched), "pilot3 requires an unmatched tuned trial")
    pair = SimpleNamespace(worktree=a.work.resolve(strict=True),
                           base=a.base.resolve(strict=True), trial=a.trial.resolve(strict=True))
    original = kit.pair(pair)
    if a.tuned:
        pair.installed = not matched
        pair.kit = a.tuned.resolve(strict=True)
        drivers, metadata, active = driver.select(pair)
        for side in driver.SIDES:
            kit.need(metadata[side]["pre_bolt"] == original[side]["cc1plus"]
                     and metadata[side]["training"] == "per-image", "different BOLT inputs")
        if pair.installed:
            kit.need(drivers["base"] == bench.p.TOOL, "unexpected installed control")
    else:
        kit.need(not matched, "--matched requires --tuned")
        active = original
        drivers = {"base": pair.base / "cxx", "leaf": pair.trial / "cxx"}
        for name in drivers:
            expected = drivers[name].parent / "cc1plus"
            kit.need(Path(kit.shared.query(drivers[name], "-print-prog-name=cc1plus")) == expected,
                     "incorrect compiler selection")
    result, hashes = {}, {}
    for mode, side in zip(bench.MODES, driver.SIDES, strict=True):
        result[mode] = drivers[side]
        hashes[mode] = active[side]["cc1plus"]
    if pilot3 is not None:
        result["base"] = released_pilot(pilot3)
        hashes["base"] = PILOT3
    return result, hashes


if __name__ == "__main__":
    cli = ArgumentParser(add_help=False, allow_abbrev=False)
    choice = cli.add_mutually_exclusive_group()
    choice.add_argument("--matched", action="store_true", help="use both sides of the BOLT kit")
    choice.add_argument("--pilot3", type=Path, help="use the published pilot3 ig++ as control")
    args, rest = cli.parse_known_args()
    if "--help" in rest or "-h" in rest:
        print("With --tuned use --matched for two fresh builds or --pilot3 PATH for the pilot3 ig++ control.")
    sys.argv[1:] = rest
    bench.select = lambda a: select(a, matched=args.matched, pilot3=args.pilot3)
    run_workload = bench.run

    def run(a, root):
        document = run_workload(a, root)
        # The common runner normally compares --tuned against installed exp2.
        # Neither alternative uses the stock frontend for the timed compilations.
        if args.matched or args.pilot3 is not None:
            document["stock"] = False
        return document

    bench.run = run
    bench.main()
