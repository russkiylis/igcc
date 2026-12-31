#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recompute the crossover statistics. Optionally compare an A/A run."""
from argparse import ArgumentParser
import json
from pathlib import Path

from run import SUITE
from paired import verify


def compare(trial, control=None):
    if trial.get("negative") is not False:
        raise ValueError("expected an A/B report")
    reports = {"ab": verify(trial, SUITE)}
    if control is not None:
        if control.get("negative") is not True or any(
            trial[k] != control[k] for k in ("image", "inputs", "host", "rounds")
        ):
            raise ValueError("A/A needs matching compiler, inputs, outputs, host and rounds")
        reports["aa"] = verify(control, SUITE)
        for name in trial["products"]:
            # A generated input lives in the run directory. Its absolute name
            # changes the dependency digest between A/B and A/A directories.
            # The runner checks all three outputs within each directory.
            width = 2 if name in SUITE.cases else 3
            if trial["products"][name][:width] != control["products"][name][:width]:
                raise ValueError("different output for " + name)
    return reports


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("control", type=Path, nargs="?")
    args = parser.parse_args()
    result = compare(json.loads(args.trial.read_bytes()),
                     json.loads(args.control.read_bytes()) if args.control else None)
    print(json.dumps(result, indent=2))
