#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare two lexer paths in one image on token-heavy synthetic sources."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "parmtail"))
from paired import Workload, main

CASES = ("punct", "macro", "names")


def source(name):
    if name == "punct":
        return (";" * 128 + "\n") * 6250
    if name == "macro":
        return "#define EMPTY " + (";" * 16) + "\n" + "EMPTY\n" * 50000
    if name == "names":
        return "extern int x;\n" * 40000
    raise ValueError("unknown lexer case")


SUITE = Workload("clex", "IGCC_TEST_CLEX", b"igcc-clex-mode=", CASES, CASES, source,
                 ("-quiet", "-std=gnu++20", "-nostdinc", "-O2", "-frandom-seed=1"))


if __name__ == "__main__":
    main(SUITE)
