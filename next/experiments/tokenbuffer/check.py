#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Probe lexer growth near boundaries of 24-byte cp_token GC buffers."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory

from measure import cc, digest


def filler(tokens):
    return (";" * 256 + "\n") * (tokens // 256) + ";" * (tokens % 256) + "\n"


def inputs():
    data = ",".join(map(str, range(256)))
    for shift in range(18, 26):
        capacity = ((1 << shift) - 8) // 24
        yield True, filler(capacity - 1) + """#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-variable"
int probe() { int unused; return 3; }
#pragma GCC diagnostic pop
"""
        yield True, filler(capacity - 16) + f"""constexpr unsigned char table[] = {{{data}}};
static_assert(table[255] == 255);
int get(int n) {{return table[n];}}
"""
        yield False, filler(capacity + 1) + "template<class T> struct Bad { T missing = ; };\n"


def check(images, work):
    (work / "tmp").mkdir()
    path = work / "growth.cc"
    opts = ["-quiet", "-std=gnu++20", "-nostdinc", "-Wall", "-O2", "-frandom-seed=1"]
    for i, (good, text) in enumerate(inputs(), 1):
        path.write_text(text)
        left, right = [cc.compile_one(image, path, opts, work, good)[1] for image in images]
        if left != right:
            raise ValueError(("compiler outputs differ", i))
    print("Matched", i, "growth cases")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("trial", type=Path)
    args = parser.parse_args()
    binaries = [x.resolve(strict=True) for x in (args.base, args.trial)]
    if digest(binaries[0]) == digest(binaries[1]):
        parser.error("need distinct cc1plus images")
    with TemporaryDirectory() as directory:
        check(binaries, Path(directory).resolve())
