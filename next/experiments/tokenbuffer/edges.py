#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Probe allocation boundaries and medium-size C++ inputs, without PCH."""
from argparse import ArgumentParser
import json
from pathlib import Path

from measure import digest, sample

# These are observed capacities on the 24-byte cp_token, 8-byte prefix build.
# Inputs include one EOF token. Semicolons are separate empty declarations.
LIMITS = [((1 << shift) - 8) // 24 for shift in range(19, 25)]
CASES = {f"empty-{n}": n for limit in LIMITS for n in (limit, limit + 1)}
CASES.update({f"aliases-{n}": n for n in (50_000, 100_000, 150_000, 200_000)})


def source(name):
    n = CASES[name]
    if name.startswith("empty-"):
        lines, tail = divmod(n - 1, 256)
        return (";" * 256 + "\n") * lines + ";" * tail + "\n"
    # Template prefix = 10 tokens, suffix = 12, EOF = 1. Each alias = 8.
    aliases, padding = divmod(n - 23, 8)
    return ("template<int N> struct Box {};\n"
            + "".join(f"using T{i} = Box<{i % 257}>;\n" for i in range(aliases))
            + ";" * padding + "\nint size(){return sizeof(T0);}\n")


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("control", "trial", "work"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--checking", action="store_true", help="enable runtime -fchecking=2")
    args = parser.parse_args()
    if args.rounds not in range(2, 33, 2):
        parser.error("need even 2..32 rounds")
    images = {"base": args.control.resolve(strict=True), "step": args.trial.resolve(strict=True)}
    hashes = {side: digest(path) for side, path in images.items()}
    if len(set(hashes.values())) != 2:
        parser.error("need distinct compilers")
    work = args.work.resolve()
    work.mkdir(mode=0o700)
    (work / "tmp").mkdir(mode=0o700)
    flags = ["-quiet", "-nostdinc", "-std=gnu++20", "-O2", "-frandom-seed=1"]
    if args.checking:
        flags.append("-fchecking=2")
    report = dict(images=hashes, checking=args.checking, reverse=args.reverse, cases={})
    for name in reversed(CASES) if args.reverse else CASES:
        path = work / "edge.cc"
        path.write_text(source(name))
        before, rows, expected = digest(path), [], None
        for i in range(args.rounds):
            row = {}
            for side in reversed(images) if (i % 2) ^ args.reverse else images:
                row[side], result = sample(images[side], path, flags, work)
                if expected is None:
                    expected = result
                if result != expected:
                    raise ValueError(("different assembly, dependencies or diagnostics", name, side, i))
            rows.append(row)
        if before != digest(path):
            raise ValueError("input changed")
        report["cases"][name] = dict(input=before, products=expected, rows=rows)
    if hashes != {side: digest(path) for side, path in images.items()}:
        raise ValueError("compiler changed")
    with (work / "report.json").open("x") as output:
        json.dump(report, output, indent=2)


if __name__ == "__main__":
    main()
