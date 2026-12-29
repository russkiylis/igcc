# SPDX-License-Identifier: GPL-3.0-or-later
"""Runtime-only uses, with a forced inline copy and an address-taken function."""
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"constant_use"))
import case
import try_use
from case import require,SPLICE,obs,change,edits,run,TOOL,digest

FLAGS=("c++17","c++20","c++23","c++26")
MODES={"default":"","inline":"inline ","force":"inline __attribute__((always_inline)) ",
       "scoped":"[[gnu::always_inline]] inline "}
TAIL="""
int (*volatile indirect)(int, int) = &allowed;

int main(int argc, char **)
{
    const int tag = allowed(argc, argc) ? 27 : 13;
    return indirect(argc, argc + 1) ? tag : 1;
}
"""


def inputs(kind):
    source=(case.LIMIT+MODES[kind]+case.ORDINARY+TAIL).encode()
    before=b"i <= limit(right)"
    require(source.count(before)==1,"unrecognized loop")
    return source,source.replace(before,b"i < limit(right)")


def expanded():
    original=case.safe().decode()
    point='    if (DECL_DECLARED_CONSTEXPR_P(observing) || DECL_IMMEDIATE_FUNCTION_P(observing)) return;'
    current=change(original,'#include "cp/cp-tree.h"','#include "cp/cp-tree.h"\n#include "stringpool.h"\n#include "attribs.h"')
    return change(current,point,point+'''
    // A separate addressable body does not prove the absence of an inlined copy.
    if (DECL_DISREGARD_INLINE_LIMITS(observing) ||
        lookup_attribute("always_inline",DECL_ATTRIBUTES(observing))) return;''').encode()


def hashes():
    return dict(earlier=case.inputs(),source=digest(expanded()),
                scripts={k:digest((HERE/k).read_bytes()) for k in ("inline_body.py","compare_inline.py")},
                programs={k:[digest(v) for v in inputs(k)] for k in MODES})
