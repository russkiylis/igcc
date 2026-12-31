#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the first PCH-capable read on two paths in the same test image."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess

from run import SUITE


def check(image, work):
    (work / "test.cc").write_text('#include "header.hpp"\nint use(){ return foo(); }\n')
    header = work / "header.hpp.gch"
    (work / "header.hpp").write_text(
        "#pragma once\n#define MEMBER(T) using value = T\n"
        "template<class T> struct X { MEMBER(T); };\n"
        + "".join(f"using Item{i} = X<int>;\n" for i in range(3200))
        + "inline int foo(){return sizeof(Item3199::value);}\n")
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000", TMPDIR=str(work))

    def compile_one(mode, *args):
        marker = SUITE.marker + str(mode).encode() + b"\n"
        env[SUITE.selector] = str(mode)
        p = subprocess.run([image, "-quiet", "-std=gnu++20", "-nostdinc", "-O2", "-fPIC",
                            "-frandom-seed=1", "-fchecking=2", *args],
                           cwd=work, capture_output=True, env=env, timeout=60)
        if (p.returncode or p.stdout or p.stderr.count(marker) != 1
                or p.stderr.count(SUITE.marker) != 1 or b"internal compiler error" in p.stderr):
            raise ValueError(("compilation failed", mode, p.stderr[:320]))
        return p.stderr.replace(marker, b"")

    def digest(name):
        payload = (work / name).read_bytes()
        if not payload:
            raise ValueError("empty output")
        return sha256(payload).digest()

    header.unlink(missing_ok=True)
    compile_one(0, "test.cc", "-o", "plain.s")
    reference = digest("plain.s")
    products = set()
    for writer in (0, 1):
        header.unlink(missing_ok=True)
        compile_one(writer, "--output-pch", header.name, "header.hpp", "-o", "create.s")
        if not header.stat().st_size:
            raise ValueError("empty PCH")
        for reader in (0, 1):
            for path in ("read.d", "read.s"):
                (work / path).unlink(missing_ok=True)
            diag = compile_one(reader, "-H", "-Werror=invalid-pch", "-fpch-deps",
                               "-MD", "read.d", "-MT", "test.o", "test.cc", "-o", "read.s")
            if not any(s.startswith(b"! ") and s.endswith(b"header.hpp.gch") for s in diag.splitlines()):
                raise ValueError("PCH was not loaded")
            if digest("read.s") != reference:
                raise ValueError(("PCH changed assembly", writer, reader))
            products.add((diag, digest("read.d")))
    if len(products) != 1:
        raise ValueError("PCH changed diagnostics or dependencies")
    print("Matched all four same-image PCH writer and reader combinations")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as root:
        check(args.image.resolve(strict=True), Path(root).resolve())
