#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time ordinary and hidden friend overloads in a single test image."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "parmtail"))
from paired import Workload, main

FORMS = {
    "global": "struct T{0}{{}}; int lookup(T{0});\n",
    "friend": "struct T{0} {{ friend int lookup(T{0}); }};\n",
    "last": "struct T{0}{{}}; int lookup(int,T{0});\n",
    "stream": "struct T{0} {{ friend Stream& operator<<(Stream&,const T{0}&); }};\n",
}
SMALL = tuple(f"small-{n}" for n in (1, 2, 4, 8, 16))
CASES = tuple(f"{kind}-{n}" for kind in FORMS for n in (256, 1024, 2048)) + SMALL


def groups(width):
    # The distinct anchor overloads guarantee that the selector runs even
    # if none of the 16,384 test declarations share a name.
    anchor = "void anchor(int); void anchor(double);\n"
    types = "".join(f"struct Arg{i} {{}};\n" for i in range(width))
    decls = "".join(f"int key{i // width}(Arg{i % width});\n" for i in range(16_384))
    return anchor + types + decls + "int use(Arg0 q) {return key0(q); }\n"


def source(name):
    if name not in CASES:
        raise ValueError("unknown overload case")
    kind, n = name.split("-")
    if kind == "small":
        return groups(int(n))
    body = "".join(FORMS[kind].format(i) for i in range(int(n)))
    if kind == "stream":
        return "struct Stream {};\n" + body + "Stream& use(Stream& s,T0 q){return s << q;}\n"
    if kind == "last":
        return body + "int use(T0 q) {return lookup(1,q);}\n"
    return body + "int use(T0 q) {return lookup(q);}\n"


SUITE = Workload("firstparam", "IGCC_TEST_FIRSTPARAM", b"igcc-firstparam-mode=",
                 CASES, ("global-2048", "friend-2048"), source,
                 ("-quiet", "-std=gnu++20", "-nostdinc", "-O2", "-frandom-seed=1"))


if __name__ == "__main__":
    main(SUITE)
