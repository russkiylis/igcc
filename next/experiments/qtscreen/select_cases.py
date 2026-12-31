#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Choose a held-out set from a baseline-only scan, before comparing any variants."""
from argparse import ArgumentParser
import json
from pathlib import Path

from census import PIN, cc

NODE = "interfaces/nodeinstanceserverinterface.cpp"
LEGACY = tuple(cc.QT.values())


def choose(cases):
    if not ({NODE,*LEGACY} <= set(cases)):
        raise ValueError("missing reference inputs")
    candidates = set(cases) - set(LEGACY)
    selected = {NODE:"required metatype registration"}
    # Alternate the three rankings. Never train the selection on trial/control ratios.
    rankings = (("cpu_ns", lambda row:row["timing"][1]),
                ("assembly_bytes", lambda row:row["assembly_bytes"]),
                ("dependencies", lambda row:row["dependencies"]))
    for i in range(5):
        key, metric = rankings[i % len(rankings)]
        candidate = min(candidates-set(selected), key=lambda p:(-metric(cases[p]),p))
        selected[candidate] = key
    return selected


def freeze(data):
    if data["cmake"] != PIN:
        raise ValueError("manifest mismatch")
    cases = data["cases"]
    selected = choose(cases)
    return dict(cmake=PIN, legacy=list(LEGACY), heavy=selected,
                hashes={n:cases[n]["input"] for n in [*LEGACY,*selected]})


def combine(first, second):
    """Keep both baseline timings and a single verified copy of each product digest."""
    for field in ("host","image","seed","cmake","omitted"):
        if first[field] != second[field]:
            raise ValueError("different census metadata")
    if first.get("reverse",False) or not second.get("reverse",False):
        raise ValueError("need a forward pass followed by a reversed pass")
    if list(first["cases"]) != list(reversed(second["cases"])):
        raise ValueError("expected reversed order")
    rows = {}
    for name,row in first["cases"].items():
        other = second["cases"][name]
        if row != {**other,"timing":row["timing"]}:
            raise ValueError("different compiler products or inputs " + name)
        rows[name] = {**row,"reverse_timing":other["timing"]}
    return {**first,"cases":rows}


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path)
    cli.add_argument("manifest", type=Path)
    cli.add_argument("--repeat",type=Path)
    cli.add_argument("--evidence",type=Path)
    args = cli.parse_args()
    if bool(args.repeat) != bool(args.evidence):
        cli.error("use --repeat with --evidence")
    data = json.loads(args.report.read_bytes())
    frozen = freeze(data)
    if args.repeat:
        merged = combine(data,json.loads(args.repeat.read_bytes()))
        with args.evidence.open("x") as out:
            json.dump(merged,out,indent=2)
            out.write("\n")
    with args.manifest.open("x") as out:
        json.dump(frozen,out,indent=2)
        out.write("\n")
    for path, reason in frozen["heavy"].items():
        c = data["cases"][path]
        print(path, reason, round(c["timing"][1]/1e6), c["assembly_bytes"], c["dependencies"])
