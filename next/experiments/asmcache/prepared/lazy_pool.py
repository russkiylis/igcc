#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent GCC 16.2 experiment. Defer the RTX lookup table until its first insertion."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PIN = "14e84127bd18f6f31ec3d186a1eb7dfdb951e7c14c261156975290ece0cabb9e"
INIT = b"  pool->const_rtx_htab = hash_table<const_rtx_desc_hasher>::create_ggc (31);"
FIND = b"  slot = pool->const_rtx_htab->find_slot_with_hash (&tmp, hash, INSERT);"


def render(source, base=False):
    data = (source/"gcc/varasm.cc").read_bytes()
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected original GNU GCC 16.2 gcc/varasm.cc")
    if base:
        return data
    # Keep the list, offset, target choice and GC layout intact. No trace hooks.
    if data.count(b"->const_rtx_htab") != 2 or data.count(INIT) != 1 or data.count(FIND) != 1:
        raise ValueError("unexpected RTX constant table users")
    data = data.replace(INIT, b"  pool->const_rtx_htab = nullptr;")
    return data.replace(FIND, b"  if (!pool->const_rtx_htab)\n  " + INIT + b"\n#line 4216\n" + FIND)


def build(work, output, base):
    # Reuse the private relink recipe, its limits and checks, with this generator.
    with TemporaryDirectory(dir=work, prefix="pool-relink-") as temp:
        folder = Path(temp)/"asmcache/prepared"
        folder.mkdir(parents=True)
        shutil.copyfile(HERE.parent.parent/"backend.mk", Path(temp)/"backend.mk")
        shutil.copyfile(HERE.parent/"varasm/build", folder/"build")
        shutil.copyfile(__file__, folder/"generate.py")
        subprocess.run(["bash", folder/"build", work, output, *(["base"] if base else [])],
                       check=True)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path, help="GCC source root, or private work root with --build")
    cli.add_argument("output", type=Path, help="new varasm.cc, or fresh output directory with --build")
    cli.add_argument("--base", action="store_true")
    cli.add_argument("--build", action="store_true")
    options = cli.parse_args()
    if options.build:
        build(options.source.resolve(strict=True), options.output.absolute(), options.base)
    else:
        raw = render(options.source, options.base)
        with options.output.open("xb") as fp:
            fp.write(raw)


if __name__ == "__main__":
    main()
