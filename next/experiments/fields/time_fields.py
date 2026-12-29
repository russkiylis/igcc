#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from trials import Spec, main

SPEC=Spec("IGCC_EXPERIMENT_FIELDS","igcc-fields",
          ("normal","last","small","large"),
          ("requests","eligible","admitted","hits","visits","avoided","fields","saved_fields",
           "unproven","negative","conflict","max_length"),
          "tree.cc",HERE/"time_fields.py")
BASIC=("main","addkitoperation","tasks","lexer")

if __name__=="__main__":
    main(SPEC,BASIC)
