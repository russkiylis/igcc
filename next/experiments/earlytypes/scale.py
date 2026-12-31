#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time classes with unique fields, methods or aliases. No headers or PCH."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "exprstack"))
from compare import compile_one, digest

FORMS = {"fields": "int key%d;", "methods": "int key%d();", "aliases": "using key%d = int;"}
CASES = {f"{form}-{count}": (form, count) for form in FORMS for count in (512, 2048, 4096)}


def source(name):
    form, count = CASES[name]
    body = "\n".join(FORMS[form] % i for i in range(count))
    return "struct Class {\n" + body + "\n};\nint size(){return sizeof(Class);}\n"


def main():
    cli = ArgumentParser(description=__doc__)
    for arg in ("base", "leaf", "work"):
        cli.add_argument(arg, type=Path)
    cli.add_argument("--rounds", type=int, default=8)
    cli.add_argument("--reverse", action="store_true")
    args = cli.parse_args()
    if args.rounds not in range(2, 65, 2):
        cli.error("need even 2..64 rounds")
    images = {"base": args.base.resolve(strict=True), "leaf": args.leaf.resolve(strict=True)}
    report = {"images": {k: digest(v) for k, v in images.items()}, "cases": {}}
    if len(set(report["images"].values())) != 2:
        cli.error("need distinct compiler images")
    work = args.work.resolve()
    work.mkdir(mode=0o700)
    (work / "tmp").mkdir(mode=0o700)
    flags = ["-quiet", "-std=gnu++20", "-nostdinc", "-O2", "-frandom-seed=1"]
    for name in reversed(CASES) if args.reverse else CASES:
        path = work / (name + ".cc")
        path.write_text(source(name))
        before, rows, expected = digest(path), [], None
        for i in range(-1, args.rounds):  # Ignore one warm-up pair.
            row = {}
            for side in reversed(images) if i % 2 else images:
                row[side], products = compile_one(images[side], path, flags, work, True)
                if expected is None:
                    expected = products
                if products != expected:
                    raise ValueError(("compiler outputs differ", name, side, i))
            if i >= 0:
                rows.append(row)
        if before != digest(path):
            raise ValueError(("input changed", name))
        report["cases"][name] = dict(input=before, products=expected, rows=rows)
    if report["images"] != {k: digest(v) for k, v in images.items()}:
        raise ValueError("compiler changed")
    with (work / "report.json").open("x") as output:
        json.dump(report, output, indent=2)


if __name__ == "__main__":
    main()
