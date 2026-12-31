#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate crossover schedules, outputs and matched controls for the lexer trial."""
from argparse import ArgumentParser
import json
from pathlib import Path

from run import SUITE
from paired import verify


def compare(trial, control):
    if trial.get("negative") is not False or control.get("negative") is not True:
        raise ValueError("supply A/B followed by A/A")
    if any(trial[k] != control[k] for k in ("host", "image", "inputs", "rounds", "seed")):
        raise ValueError("unmatched host, image, input or schedule")
    result = {key: verify(data, SUITE) for key, data in (("ab", trial), ("aa", control))}
    for case, digests in trial["products"].items():
        # The generated source file's absolute path differs between fresh
        # directories.  Its dependency digest is stable within each block.
        width = 2 if case in SUITE.cases else 3
        if digests[:width] != control["products"][case][:width]:
            raise ValueError("output changed for " + case)
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("control", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(json.loads(args.trial.read_bytes()),
                             json.loads(args.control.read_bytes())), indent=2))
