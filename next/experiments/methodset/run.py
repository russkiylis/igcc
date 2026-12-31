#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screen short and long method overload sets in the same GCC image."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"parmtail"))
try:
    from paired import Workload, main
finally:
    sys.path.pop(0)

KINDS = ("distinct", "prefix", "const", "alias")
CASES = tuple(f"{k}-{n}" for k in KINDS for n in (128,512,1024,2048,4096))
CASES += tuple(f"short-{n}" for n in (1,2,4,8,16,32))


def source(name):
    if name not in CASES:
        raise ValueError("unrecognized input")
    kind, arg = name.split("-")
    width = int(arg)
    count = 2048 if kind=="short" else width
    prefix = "int, " if kind=="prefix" else ""
    suffix = " const" if kind=="const" else ""
    form = "Alias" if kind=="alias" else "Tag"
    body = [f"int f{i//width}({prefix}{form}<{i%width}>){suffix};" for i in range(count)]
    return ("template<int> struct Tag {};\ntemplate<int I> using Alias = Tag<I>;\nstruct C {\n"
            + "\n".join(body) + "\n};\nint size(){return sizeof(C);}\n")


SUITE = Workload("methodset", "IGCC_TEST_METHODSET", b"igcc-methodset-mode=", CASES,
                 ("short-2","short-8","short-32","distinct-2048","prefix-2048","const-2048"),
                 source, ("-quiet","-std=gnu++20","-nostdinc","-O2","-frandom-seed=1"))


if __name__ == "__main__":
    main(SUITE)
