# SPDX-License-Identifier: GPL-3.0-or-later
"""Speculate only on members already seen in other returns of the very same C++ function."""
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"splice"))
from semantic import CODES,Input,single,require,patch


def forecast(before,edit,source):
    if edit.kind=="compare":
        label=CODES[edit.after]
        return Input(source.key,label,0,label)
    other=edit.after.decode("ascii")
    ids={n.decl for group in before.values() for n in group
         if n.key[0]==source.key[0] and n.code=="return_expr" and n.word==other and n.decl}
    num=single(sorted(ids),"unambiguous prior reference")
    return Input(source.key,"return_expr",num,other)


def predict(session,items):
    expected=[forecast(session.before,e,old) for e,old,_ in items]
    records=[patch(e,old,value,lower,session.codes)
             for (e,old,lower),value in zip(items,expected,strict=True)]
    return expected,records


def agreement(actual,expected):
    require(len(actual)==len(expected),"missing or extra parsed expressions")
    for candidate in expected:
        records=actual.get(candidate.key[1:],())
        require(single(records,"fresh typed expression")==candidate,"C++ compiler rejected prediction")
