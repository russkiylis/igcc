#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replace only files.o in a private, regular LLVM archive and verify every member."""
from argparse import ArgumentParser
from pathlib import Path
import shutil
import subprocess

AR = "llvm-ar-19"


def members(archive):
    with archive.open("rb") as f:
        if f.read(8) != b"!<arch>\n":
            raise ValueError("expected a regular archive, not a thin archive")
    names = subprocess.check_output([AR, "t", archive], text=True).splitlines()
    if len(names) != len(set(names)) or names.count("files.o") != 1:
        raise ValueError("expected unique members including files.o")
    if any(not name.endswith(".o") or "/" in name or name.startswith("-") for name in names):
        raise ValueError("expected plain object file names")
    return names


def replace(original, out):
    archive = out / "libcpp.a"
    obj = out / "files.o"
    expected = obj.read_bytes()
    if not expected.startswith(b"BC\xc0\xde"):
        raise ValueError("expected LLVM bitcode for the replacement files.o")
    names = members(original)
    with original.open("rb") as src, archive.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    subprocess.run([AR, "rcs", archive, obj], check=True)
    if members(archive) != names:
        raise ValueError("archive order changed")
    for name in names:
        old = expected if name == "files.o" else subprocess.check_output([AR, "p", original, name])
        if subprocess.check_output([AR, "p", archive, name]) != old:
            raise ValueError("unexpected archive member " + name)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    replace(args.original, args.out)
