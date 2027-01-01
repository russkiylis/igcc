#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile x86 integer moves, target attributes, tied asm and fallback cases."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os

from large import FIELDS, digest, need, sample

SOURCE = Path(__file__).with_name("moves.cc")
COMMON = ("-quiet", "-nostdinc", "-fPIC", "-fpreprocessed", "-fdiagnostics-color=never",
          "-frandom-seed=iramove")
CASES = (
    ("-std=gnu++98", "-O0", "-g0", "-m64"),
    ("-std=c++11", "-O0", "-g3", "-m32", "-mregparm=3"),
    ("-std=c++14", "-Og", "-g", "-m64", "-mno-mmx"),
    ("-std=c++17", "-O2", "-g0", "-m64", "-mno-sse2", "-mno-sse", "-mno-mmx"),
    ("-std=gnu++20", "-O0", "-g", "-m32", "-mno-sse", "-mno-mmx"),
    ("-std=c++20", "-O2", "-g", "-m32", "-mavx2"),
    ("-std=c++23", "-Os", "-g0", "-m64", "-mavx2", "-fira-algorithm=priority"),
    ("-std=c++26", "-O3", "-g3", "-m64", "-mavx512f", "-mavx512bw", "-mavx512vl"),
    ("-std=c++20", "-O0", "-g0", "-m64", "-mavx512f", "-mavx512dq", "-mavx512vl"),
    ("-std=c++20", "-O2", "-g", "-m64", "-ffixed-r8", "-ffixed-r9", "-ffixed-r10"),
    ("-std=c++20", "-O0", "-g", "-m64", "-fchecking=2"),
)


def run(a):
    os.umask(0o077)
    need(not a.report.exists() and not a.report.is_symlink(), "choose a fresh output file")
    need(bool(a.base) == bool(a.trial), "supply both independent images or neither")
    image = a.paired.resolve(strict=True)
    images = {"0": image, "1": image}
    for role in ("base", "trial", "audit"):
        path = getattr(a, role)
        if path:
            images[role] = path.resolve(strict=True)
    pins = {role: digest(path) for role, path in images.items()}
    need(len(set(pins.values())) == len(pins) - 1, "duplicate control or audit image")
    rows = []
    with TemporaryDirectory(dir=a.report.parent) as directory:
        root = Path(directory).resolve()
        (root / "settings.ii").write_bytes(SOURCE.read_bytes())
        prefix = "-fdebug-prefix-map=" + str(root) + "=/build"
        for flags in CASES:
            expected = stats = None
            for role, path in images.items():
                _, product, audit = sample(path, root, role, (*COMMON, prefix, *flags))
                if expected is None:
                    expected = product
                need(product == expected, "different assembly or diagnostics")
                need(not product["diagnostic_bytes"], "unexpected warning")
                if role == "audit":
                    stats = audit
                    need(stats["calls"] > 0, "IRA did not run")
                    if "-fchecking=2" in flags:
                        need(stats["hits"] == 0, "bypassed checking mode")
                    else:
                        need(0 < stats["hits"] < stats["calls"], "missing shortcut or fallback")
            rows.append(dict(flags=flags, products=expected, audit=stats))
    need(all(digest(path) == pins[k] for k, path in images.items()), "compiler changed")
    totals = None
    if a.audit:
        totals = {key: sum(r["audit"][key] for r in rows) for key in FIELDS}
        need(all(totals.values()), "expected all three move widths")
    with a.report.open("x") as output:
        json.dump(dict(input=digest(SOURCE), images=pins, cases=rows, totals=totals),
                  output, sort_keys=True, indent=2)
        output.write("\n")
    print("matched", len(rows), "cases,", len(pins), "states,", totals)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("paired", type=Path)
    cli.add_argument("report", type=Path)
    cli.add_argument("--base", type=Path)
    cli.add_argument("--trial", type=Path)
    cli.add_argument("--audit", type=Path)
    run(cli.parse_args())
