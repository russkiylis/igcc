#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the joint private compiler on existing x86 fixtures."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os

from large import PILOT, digest, encode, load, mode, need, sample, selectors

moves = load("stackx_moves_cases", PILOT / "iramove/check.py")
calls = load("stackx_calls_cases", PILOT / "callprefix/check.py")
COMMON = ("-quiet", "-nostdinc", "-fPIC", "-fpreprocessed", "-fdiagnostics-color=never",
          "-frandom-seed=stackx")


def run(a):
    os.umask(0o077)
    need(not a.report.exists() and not a.report.is_symlink(), "choose a fresh report")
    images, pins = selectors(a.image, a.states, a.audit, a.trial)
    source = b"\n" + moves.SOURCE.read_bytes()
    extra = moves.CASES
    if "2" in a.states:
        rows = load("stackx_cost_cases", PILOT / "costrow/check.py")
        source += b"\n" + (PILOT / "costrow/tls.cc").read_bytes()
        extra = rows.CASES
    cases = calls.CASES + tuple(("plain", *flags) for flags in extra)
    result = []
    with TemporaryDirectory(dir=a.report.parent) as directory:
        root = Path(directory).resolve()
        prefix = "-fdebug-prefix-map=" + str(root) + "=/build"
        for kind, *flags in cases:
            inputs = calls.program(kind) + source
            if "-mx32" in flags:
                # GCC rejects ms_abi on x32. Keep the call under the native ABI.
                marker = b"__attribute__((ms_abi))"
                need(inputs.count(marker) == 1, "unexpected mixed-ABI fixture")
                inputs = inputs.replace(marker, b"")
            (root / "settings.ii").write_bytes(inputs)
            products = stats = None
            dump = "-fdump-rtl-ira=cost.dump" in flags
            for state in (*a.states, *(("audit",) if a.audit else ())):
                _, observed, values = sample(images, root, state, (*COMMON, prefix, *flags))
                if dump:
                    observed["ira"] = digest(root / "cost.dump")
                    (root / "cost.dump").unlink()
                if products is None:
                    products = observed
                need(products == observed and not observed["diagnostic_bytes"],
                     f"unexpected compiler output for {kind} {flags} {state}")
                if state == "audit":
                    stats = values
                    if "-fchecking=2" in flags:
                        need(not stats["ira"]["hits"] and not stats["calls"]["matched"],
                             "checking was bypassed")
                    # The IRA dump covers only one pass. Other DF rescans
                    # can still run before and after that dump is open.
                    if kind == "global":
                        need(not stats["calls"]["matched"], "call-prefix fallback missing")
                    if "cost" in stats and ("-fchecking=2" in flags or dump):
                        need(not stats["cost"]["hits"], "cost fallback missing")
            result.append(dict(kind=kind, flags=flags, input=sha256(inputs).hexdigest(),
                               products=products, audit=stats))
    need(encode(images) == pins, "compiler changed")
    totals = {}
    if a.audit:
        for unit in result[0]["audit"]:
            totals[unit] = {k: sum(row["audit"][unit][k] for row in result)
                            for k in result[0]["audit"][unit]}
        need(totals["ira"]["hits"] and totals["calls"]["skipped"]
             and totals["calls"]["restored"], "missing coverage")
        if "2" in a.states:
            need(all(totals["cost"].values()), "missing cost cases")
    with a.report.open("x") as file:
        json.dump(dict(states=a.states, images=pins, cases=result, totals=totals), file,
                  indent=2, sort_keys=True)
        file.write("\n")
    print("matched", len(result), "cases, states", a.states, totals)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("image", type=Path)
    cli.add_argument("report", type=Path)
    cli.add_argument("--states", choices=("01", "02", "12", "012"))
    cli.add_argument("--trial", type=Path)
    cli.add_argument("--audit", type=Path)
    args = cli.parse_args()
    if args.states is None:
        args.states = "012" if mode(args.image.resolve()) == "paired" else "01"
    run(args)
