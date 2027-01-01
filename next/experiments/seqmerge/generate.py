#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the exact GCC 16.2 merge function and the candidate in a temporary fixture."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PIN = "11110529c9d1dc3b7943540815784796626fd3f5b7a45a1d18e2bf11c090a727"


def split(raw):
    if sha256(raw).hexdigest() != PIN:
        raise ValueError("expected pristine GCC 16.2 c-common.cc")
    lines = raw.splitlines(keepends=True)
    block = b"".join(lines[1925:1955])
    if not block.startswith(b"static void\nmerge_tlist (") or not block.endswith(b"}\n"):
        raise ValueError("review definition boundaries")
    return block


def variant(block, mode):
    if mode == "fused":
        return (HERE/"merge.inc").read_bytes()
    if mode == "empty":
        return block.replace(b"  struct tlist **end = to;",
                             b"  if (!add) return;\n  struct tlist **end = to;")
    if mode == "control":
        return block
    raise ValueError("unknown variant")


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--cxx", default="c++")
    cli.add_argument("--variant", choices=("control", "empty", "fused"), default="fused")
    cli.add_argument("--audit", action="store_true")
    cli.add_argument("--sanitize", action="store_true")
    opt = cli.parse_args()
    if opt.sanitize and not opt.audit:
        cli.error("run sanitizers only for the comparison")
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        block = split((opt.source/"gcc/c-family/c-common.cc").read_bytes())
        (path/"original.inc").write_bytes(block)
        (path/"selected.inc").write_bytes(variant(block, opt.variant))
        flags = ["-O3"] if not opt.audit else ["-O1", "-DAUDIT"]
        if opt.sanitize:
            flags += ["-fno-omit-frame-pointer", "-fsanitize=address,undefined"]
        subprocess.run([opt.cxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", *flags,
                        "-I", path, HERE/"exercise.cc", "-o", path/"test"], check=True)
        subprocess.run([path/"test"], check=True, timeout=90)


if __name__ == "__main__":
    main()
