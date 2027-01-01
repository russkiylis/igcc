#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the cost table on x86 moves, TLS, per-function targets and dump mode."""
from argparse import ArgumentParser
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os

from large import FIELDS, digest, need, sample

HERE = Path(__file__).resolve().parent
spec = spec_from_file_location("costrow_cases", HERE.parent / "iramove/check.py")
moves = module_from_spec(spec)
spec.loader.exec_module(moves)
COMMON = moves.COMMON
CASES = moves.CASES + (
    ("-std=c++20", "-O0", "-g0", "-mx32"),
    ("-std=c++20", "-O0", "-g0", "-m64", "-mapxf"),
    ("-std=c++20", "-O0", "-g0", "-m64", "-mavx10.2"),
    ("-std=c++20", "-O0", "-g0", "-m64", "-mno-sse", "-mno-sse2", "-mno-mmx"),
    ("-std=c++20", "-O2", "-g0", "-m64", "-fno-pic", "-ftls-model=local-exec"),
    ("-std=c++20", "-O0", "-g0", "-m64", "-fdump-rtl-ira=cost.dump", "-fdump-noaddr"),
)


def run(a):
    os.umask(0o077)
    need(not a.report.exists() and not a.report.is_symlink(), "choose a fresh report")
    need(bool(a.base) == bool(a.trial), "supply both independent images or neither")
    image = a.paired.resolve(strict=True)
    images = {"0": image, "1": image}
    for role in ("base", "trial", "audit"):
        path = getattr(a, role)
        if path:
            images[role] = path.resolve(strict=True)
    pins = {k: digest(v) for k, v in images.items()}
    need(len(set(pins.values())) == len(pins) - 1, "duplicate control or audit binary")
    rows = []
    with TemporaryDirectory(dir=a.report.parent) as directory:
        root = Path(directory).resolve()
        src = root / "settings.ii"
        src.write_bytes(moves.SOURCE.read_bytes() + b"\n" + (HERE / "tls.cc").read_bytes())
        fingerprint = digest(src)
        prefix = "-fdebug-prefix-map=" + str(root) + "=/build"
        for flags in CASES:
            expected = stats = None
            dump = "-fdump-rtl-ira=cost.dump" in flags
            for role, binary in images.items():
                _, products, audit = sample(binary, root, role, (*COMMON, prefix, *flags))
                if dump:
                    products["ira"] = digest(root / "cost.dump")
                    (root / "cost.dump").unlink()
                if expected is None:
                    expected = products
                need(products == expected, f"output changed for {flags}")
                need(not products["diagnostic_bytes"], f"unexpected warning for {flags}")
                if role == "audit":
                    stats = audit
                    need(stats["calls"] > 0, "IRA did not run")
                    if dump or "-fchecking=2" in flags:
                        need(stats["hits"] == 0, "dump or checking mode bypassed")
                    else:
                        need(0 < stats["hits"] < stats["calls"], f"missing coverage for {flags}")
            rows.append(dict(flags=flags, products=expected, audit=stats))
        need(fingerprint == digest(src), "input changed")
    need(all(digest(path) == pins[k] for k, path in images.items()), "compiler changed")
    totals = None
    if a.audit:
        totals = {key: sum(r["audit"][key] for r in rows) for key in FIELDS}
        need(all(totals.values()), "missing shape coverage")
    with a.report.open("x") as output:
        json.dump(dict(input=fingerprint, images=pins, cases=rows, totals=totals),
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
