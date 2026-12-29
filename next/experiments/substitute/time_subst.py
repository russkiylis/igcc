#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from trials import Spec,main

SPEC=Spec("IGCC_EXPERIMENT_SUBST","igcc-subst",("normal","quals","flat","levels"),
          ("calls","parameters","flat","nested","matched","substituted","plain","qualified","unchanged"),
          "pt.cc",HERE/"time_subst.py")
BASIC=("main","addkitoperation","tasks","lexer")
if __name__=="__main__":
    main(SPEC,BASIC)
