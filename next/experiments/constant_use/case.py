# SPDX-License-Identifier: GPL-3.0-or-later
"""When a single changed C++ function also supplies a compile-time value."""
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
SPLICE=HERE.parent/"splice"
sys.path.insert(0,str(SPLICE))
import observe_stages as obs
from semantic import Snapshot,TOOL,Job,digest,edits,require,run
from compose import change

LIMIT="constexpr int limit(int value) { return value; }\n"
BODY="""{
    int count = 0;
    for (int i = left; i <= limit(right); ++i)
        ++count;
    return count;
}"""
ORDINARY="int allowed(int left, int right)\n"+BODY+"\n"
LAMBDA="constexpr auto allowed = [](int left, int right) "+BODY+";\n"
MAIN="""
int main(int argc, char **)
{
    %s int selected = allowed(5, 5) ? 27 : 13;
    return allowed(argc, argc + 1) ? selected : 1;
}
"""
FLAGS=("c++17","c++20","c++23","c++26")
CASES=("ordinary","explicit","implicit")
FILES=("case.py","try_use.py","../checkpoint/compose.py","../splice/observe_stages.py",
       "../splice/semantic.py","../splice/pause.inc","../splice/splice.cc","../splice/tokens.py",
       "../functions/build","../resume/driver.py")


def sources(kind):
    text={"ordinary":ORDINARY,"explicit":"constexpr "+ORDINARY,"implicit":LAMBDA}[kind]
    before=(LIMIT+text+MAIN%("const" if kind=="ordinary" else "constexpr")).encode()
    require(before.count(b"i <= limit(right)")==1,"input")
    return before,before.replace(b"i <= limit(right)",b"i < limit(right)")


def safe():
    src=(SPLICE/"splice.cc").read_text()
    src=change(src,'#include "tree.h"','#include "tree.h"\n#include "cp/cp-tree.h"')
    src=change(src,'    observing=static_cast<tree>(arg);\n',
               '''    observing=static_cast<tree>(arg);
    // Called after GCC decides if a lambda is implicitly constexpr.
    // No reuse of its body, even when the source has no constexpr keyword.
    if (DECL_DECLARED_CONSTEXPR_P(observing) || DECL_IMMEDIATE_FUNCTION_P(observing)) return;
''')
    return src.encode()


def inputs():
    return dict(files={k:digest((HERE/k).read_bytes()) for k in FILES},generated=digest(safe()),
                programs={k:[digest(data) for data in sources(k)] for k in CASES})
