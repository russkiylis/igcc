#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepare a small, private copy of the 228 compile-only probes for another host."""
from argparse import ArgumentParser
from base64 import b64encode
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "foldmap"))
import gxx_foldmap
import gxx_cases


def corpus(gcc):
    root = gcc / "gcc/testsuite/g++.dg"
    tests = {}
    for pattern, _, _ in gxx_cases.GROUPS:
        for src in sorted((root / pattern.split("/")[0]).rglob("*.C")):
            name = src.relative_to(root).as_posix()
            if re.fullmatch(pattern, name[:-2]):
                body = src.read_bytes()
                if not gxx_cases.SKIP.search(body):
                    tests[name] = body
    if len(tests) != 210:
        raise ValueError("expected the complete GCC 16.2 test subset")
    tests.update(gxx_foldmap.EXTRA)
    tests.update(gxx_foldmap.TYPES)
    if len(tests) != 228:
        raise ValueError("changed local test set")
    return {key: [b64encode(body).decode("ascii"), gxx_cases.flags(key)]
            for key, body in sorted(tests.items())}


def encode(gcc):
    return json.dumps(corpus(gcc), separators=(",", ":"), sort_keys=True).encode()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("gcc", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = encode(args.gcc)
    with args.output.open("xb") as out:
        out.write(gzip.compress(data, mtime=0))
    print("Uncompressed SHA256", sha256(data).hexdigest())
