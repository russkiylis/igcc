#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from trials import Spec,main

SPEC=Spec("IGCC_EXPERIMENT_IDENTIFIERS","igcc-ids",("normal","small","medium","large"),
          ("eligible","absent","found","hits","occupied","equal_tag",
           "avoided_hops","hops","compares","expansions","retired"),
          "symtab.cc",HERE/"time_ids.py")
BASIC=("main","addkitoperation","tasks","lexer")
if __name__=="__main__":
    main(SPEC,BASIC)
