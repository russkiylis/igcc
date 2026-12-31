#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""A/A timing noise only. Require two independent files with identical contents."""
from argparse import ArgumentParser
import json
from pathlib import Path
from platform import machine, system
from compare import cc, check


def main():
    cli = ArgumentParser(description=__doc__)
    for name in ("original", "rebuild", "work"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--private", type=Path)
    cli.add_argument("--sysroot", type=Path, default=Path("/"))
    cli.add_argument("--rounds", type=int, default=6)
    args = cli.parse_args()
    a, b = (x.resolve(strict=True) for x in (args.original, args.rebuild))
    image = cc.digest(a)
    if a.samefile(b) or image != cc.digest(b):
        cli.error("require two separate files with the same SHA-256")
    if args.rounds not in range(2,65,2):
        cli.error("need even rounds in 2..64")
    source = args.source.resolve(strict=True)
    work = args.work.resolve()
    if work.is_relative_to(source):
        cli.error("need a separate output directory")
    opts = cc.options(args.sysroot.resolve(), source, args.private.resolve() if args.private else None)
    work.mkdir(mode=0o700)
    (work/"tmp").mkdir(mode=0o700)
    data = dict(kind="A/A", host=[system(),machine()], sha256=image, rounds=args.rounds, cases={})
    for name, relative in cc.QT.items():
        case = check(name, source/relative, opts, work, {"base":a,"tail":b}, args.rounds)
        case["rows"] = [{("original" if k=="base" else "rebuild"):v for k,v in row.items()}
                        for row in case["rows"]]
        data["cases"][name] = case
    if not (cc.digest(a) == image == cc.digest(b)):
        raise ValueError("compiler changed")
    with (work/"report.json").open("x") as report:
        json.dump(data, report, indent=2)
        report.write("\n")


if __name__ == "__main__":
    main()
