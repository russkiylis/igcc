#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure active array bytes and the empty equivalence set independently."""
from dataclasses import replace
from pathlib import Path
from time_ira import SPEC as ALL, BASIC, main

SPEC=replace(ALL,sides=("normal","short","nogain","trim"),script=Path(__file__).resolve())

if __name__=="__main__":
    main(SPEC,BASIC)
