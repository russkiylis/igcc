# SPDX-License-Identifier: GPL-3.0-or-later
"""Tiny independent model of the scalar integer rewrites in GCC 16.2 match.pd."""
import operator

EVAL={"lt_expr":operator.lt,"gt_expr":operator.gt,"le_expr":operator.le,"ge_expr":operator.ge}
NEGATE={"lt_expr":"ge_expr","le_expr":"gt_expr","ge_expr":"lt_expr","gt_expr":"le_expr"}
TOGGLE={"lt_expr":"le_expr","le_expr":"lt_expr","gt_expr":"ge_expr","ge_expr":"gt_expr"}


def normal(code,value):
    if value>0 and code in {"lt_expr","ge_expr"}:
        return ("le_expr" if code=="lt_expr" else "gt_expr",value-1)
    if value<0 and code in {"le_expr","gt_expr"}:
        return ("lt_expr" if code=="le_expr" else "ge_expr",value+1)
    return code,value


def plan(early,late):
    old,a,b=early
    observed,lhs,rhs=late
    if old not in EVAL or observed not in EVAL:
        raise ValueError("requires two ordered comparisons")
    kind=b.partition(":")[0]
    if kind not in {"32s","32u","64s","64u"} or any(
            s.partition(":")[0]!=kind for s in (lhs,rhs,a)):
        raise ValueError("changed or unsupported type")
    if ":#" in lhs or ":#" in a or ":#" not in b or ":#" not in rhs:
        raise ValueError("not a right constant")
    value=int(b.partition(":#")[2])
    if not (2<=abs(value)<=1000000) or (kind.endswith("u") and value<0):
        raise ValueError("outside the test domain")
    op,limit=normal(old,value)
    if int(rhs.partition(":#")[2])!=limit or observed not in (op,NEGATE[op]):
        raise ValueError("unexplained lowering")
    new,updated=normal(TOGGLE[old],value)
    return (NEGATE[new] if observed!=op else new),updated
