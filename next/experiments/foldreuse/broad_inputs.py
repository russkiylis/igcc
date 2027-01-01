#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Freeze an additional self-contained sample from the GNU 16.2 g++.dg tree."""
from argparse import ArgumentParser
from base64 import b64encode
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import audit

GROUPS = (
    ("template", 256), ("cpp0x", 256), ("cpp1y", 128), ("cpp1z", 128),
    ("cpp2a", 256), ("cpp23 cpp26", 128), ("lookup", 128),
    ("inherit overload conversion", 128), ("parse", 128), ("init", 128),
    ("expr other", 128), ("ext", 128), ("gomp", 128),
)
DIALECT = dict(cpp0x="11", cpp1y="14", cpp1z="17", cpp2a="20", cpp23="23", cpp26="26")
SKIP = re.compile(rb"^\s*#(?!pragma omp)|dg-(?:additional-)?options|dg-ice|dg-require|"
                  rb"dg-additional-sources|\x00", re.M)
STRUCTURE = re.compile(rb"\b(?:template|constexpr|consteval|requires|typename|operator|struct|"
                       rb"class|virtual|decltype|using|if|for)\b")


def select(gcc, prior):
    root = gcc / "gcc/testsuite/g++.dg"
    known = {sha256(b).digest() for b, _ in prior.values()}
    records = {}
    for folders, target in GROUPS:
        buckets = ([], [])
        for folder in folders.split():
            for path in sorted((root / folder).glob("*.C")):
                body = path.read_bytes()
                name = path.relative_to(root).as_posix()
                digest = sha256(body).digest()
                if (name in prior or digest in known or not 96 <= len(body) <= 16384
                        or SKIP.search(body)):
                    continue
                known.add(digest)
                score = min(len(STRUCTURE.findall(body)), 64) * 128 + min(len(body), 4096)
                buckets[int(b"dg-error" in body)].append((-score, digest, name, body))
        # Prefer substantial examples while keeping a separate error sample.
        for rows in buckets:
            rows.sort()
        count = min(len(buckets[0]), max(3 * target // 4, target - len(buckets[1])))
        selected = buckets[0][:count] + buckets[1][:target - count]
        if len(selected) != target:
            raise ValueError((folders, len(selected), target))
        for _, digest, name, body in selected:
            folder = name.split("/")[0]
            flags = ["-std=gnu++" + DIALECT.get(folder, "20"),
                     ("-O0", "-Og", "-O1", "-O2")[digest[0] % 4], "-g0", "-fchecking=1"]
            if folder == "gomp":
                flags.append("-fopenmp")
            records[name] = [b64encode(body).decode("ascii"), flags]
    if len(records) != 2048:
        raise ValueError("unexpected sample size")
    return json.dumps(records, sort_keys=True, separators=(",", ":")).encode()


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("gcc", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--prior", type=Path, help="optional 228-case archive from freeze.py")
    args = cli.parse_args()
    data = select(args.gcc, audit.corpus(args.gcc, args.prior))
    with args.output.open("xb") as out:
        out.write(gzip.compress(data, mtime=0))
    print(len(data), sha256(data).hexdigest())
