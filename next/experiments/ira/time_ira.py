#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from trials import Spec, main

SPEC=Spec("IGCC_EXPERIMENT_IRA","igcc-ira",
          ("normal","empty","sets","both"),
          ("contexts","scans","operands","pseudos","empty","alternatives","restricted","saved",
           "snapshots","copied","unused","lists","blank","skipped_blocks"),
          "ira-costs.cc",HERE/"time_ira.py")
BASIC=("main","addkitoperation","tasks","lexer")

if __name__=="__main__":
    main(SPEC,BASIC)
