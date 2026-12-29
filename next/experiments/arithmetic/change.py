# SPDX-License-Identifier: GPL-3.0-or-later
"""Extend one confirmed C++ pattern without affecting the archived operator-only tests."""
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"normalize"))
import correct
from correct import base,require,sites,digest,TOOL
from observe_bounds import change,build,traces,Snapshot,candidates,transform,condition
from tokens import edits


def generate():
    text=correct.source().decode()
    p='#include "gimple-iterator.h"'
    text=change(text,p,p+'\n#include "ssa.h"')
    p="void keep_limit(tree_code op,tree left,tree right) {"
    text=change(text,p,(HERE/"subtract.inc").read_text()+"\n"+p+"""
    subtracts_one[total]=original_subtraction(op,left,right);""")
    p="    auto k=limits[pos];"
    return change(text,p,"""    if (subtracts_one[pos])
        return simplify_subtraction(s,left,right,old,requested);
"""+p).encode()


def inputs():
    return dict(earlier=correct.inputs(),compiled=digest(generate()),
                scripts={p:digest((HERE/p).read_bytes()) for p in ("trial_arithmetic.py","change.py","subtract.inc")})
