#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate published paired-run evidence and regenerate the elapsed and CPU summary."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from statistics import median
import json
import re

import large

HERE = Path(__file__).resolve().parent
DATA = HERE / "measurements"
METRICS = ("wall_ns", "cpu_ns")
EMPTY = sha256(b"").hexdigest()
need = large.need
INPUTS = {"settings": large.SETTINGS, "gui": large.GUI}


def keys(row, expected):
    need(type(row) is dict and row.keys() == set(expected), "unexpected report fields")


def digest(value):
    need(type(value) is str and re.fullmatch("[0-9a-f]{64}", value), "expected SHA256")


def products(row, dump=False):
    fields = {"assembly", "diagnostics", "diagnostic_bytes"}
    keys(row, fields | ({"ira"} if dump else set()))
    need(row["diagnostic_bytes"] == 0 and row["diagnostics"] == EMPTY,
         "unexpected diagnostic or nonempty hash")
    digest(row["assembly"])
    if dump:
        digest(row["ira"])


def manifest(images, audit=False):
    keys(images, {"pair", "audit"} if audit else {"pair"})
    for name, entry in images.items():
        keys(entry, ("mode", "sha256"))
        need(entry["mode"] == ("paired" if name == "pair" else "audit"), "wrong image")
        digest(entry["sha256"])
    if audit:
        need(images["pair"]["sha256"] != images["audit"]["sha256"], "duplicate auditor")


def fixtures():
    moves = large.load("report_movecases", large.PILOT / "iramove/check.py")
    calls = large.load("report_callcases", large.PILOT / "callprefix/check.py")
    costs = large.load("report_costcases", large.PILOT / "costrow/check.py")
    extra = b"\n" + moves.SOURCE.read_bytes() + b"\n" + (large.PILOT / "costrow/tls.cc").read_bytes()
    cases = calls.CASES + tuple(("plain", *flags) for flags in costs.CASES)
    need(len(cases) == 29, "fixture count changed")
    for kind, *flags in cases:
        program = calls.program(kind) + extra
        if "-mx32" in flags:
            program = program.replace(b"__attribute__((ms_abi))", b"")
        yield kind, flags, sha256(program).hexdigest()


COST = large.load("stackx_audit_schema", large.PILOT / "costrow/large.py")


def verify_audit(row, flags, kind):
    keys(row, ("ira", "calls", "cost"))
    for name, parser, prefix in (("ira", large.ira, "iramove"),
                                 ("calls", large.calls, "callprefix"),
                                 ("cost", COST, "costrow")):
        counts = row[name]
        keys(counts, parser.FIELDS)
        need(all(type(v) is int and v >= 0 for v in counts.values()), "bad audit count")
        text = "igcc-" + prefix + "-audit " + " ".join(str(counts[f]) for f in parser.FIELDS)
        need(parser.counters((text + "\n").encode()) == (b"", counts), "bad audit values")
    if "-fchecking=2" in flags:
        need(not row["ira"]["hits"] and not row["calls"]["matched"] and not row["cost"]["hits"],
             "explicit checking bypassed")
    if "-fdump-rtl-ira=cost.dump" in flags:
        need(not row["cost"]["hits"], "dump handling bypassed")
    if kind == "global":
        need(not row["calls"]["matched"], "global register handling bypassed")


def checks(check, *, audit=False):
    keys(check, ("images", "cases", "states", "totals"))
    manifest(check["images"], audit)
    need(check["states"] == "012", "missing test state")
    totals = {}
    for case, expected in zip(check["cases"], fixtures(), strict=True):
        keys(case, ("audit", "flags", "input", "kind", "products"))
        need((case["kind"], case["flags"], case["input"]) == expected, "test program changed")
        products(case["products"], "-fdump-rtl-ira=cost.dump" in case["flags"])
        if audit:
            verify_audit(case["audit"], case["flags"], case["kind"])
            for unit, counters in case["audit"].items():
                target = totals.setdefault(unit, {})
                for label, count in counters.items():
                    target[label] = target.get(label, 0) + count
        else:
            need(case["audit"] is None, "unexpected audit record")
    need(totals == check["totals"], "audit totals changed")


def summary(blocks):
    data = {}
    for key in METRICS:
        a = [b["base"][key] for b in blocks]
        b = [b["trial"][key] for b in blocks]
        ratios = [right / left for left, right in zip(a, b, strict=True)]
        data[key] = {"base_seconds": median(a) / 1e9, "trial_seconds": median(b) / 1e9,
                     "saved_percent": (1 - median(ratios)) * 100,
                     "faster": sum(x < 1 for x in ratios), "pairs": len(ratios)}
    return data


def validate(full, check, audit):
    keys(full, ("base", "trial", "switched", "states", "images", "flags", "experiment",
                "rounds", "cases"))
    need(full["states"] == "02" and full["switched"] is True
         and full["base"] == "base" and full["trial"] == "trio"
         and full["experiment"] == "stackx" and full["flags"] == large.FLAGS
         and full["rounds"] == 2, "wrong comparison")
    checks(check)
    checks(audit, audit=True)
    need(full["images"] == check["images"], "different native image")
    keys(full["cases"], INPUTS)
    result = {}
    for name, pin in INPUTS.items():
        case = full["cases"][name]
        keys(case, ("audit", "blocks", "input", "products", "trial_over_base"))
        need(case["input"] == pin and case["audit"] is None, "input or audit changed")
        products(case["products"])
        for block, order in zip(case["blocks"], ("AB", "BA"), strict=True):
            keys(block, ("order", "base", "trial"))
            need(block["order"] == order, "unexpected pair order")
            for side in ("base", "trial"):
                keys(block[side], METRICS)
                need(all(type(n) is int and n > 0 for n in block[side].values()), "bad timing")
        need(large.ratios(case["blocks"]) == case["trial_over_base"], "reported ratios changed")
        result[name] = summary(case["blocks"])
    # Sum elapsed nanoseconds within each order before taking a ratio.
    combined = [{side: {metric: sum(case["blocks"][n][side][metric]
                                   for case in full["cases"].values())
                        for metric in METRICS}
                 for side in ("base", "trial")} for n in range(full["rounds"])]
    result["sum"] = summary(combined)
    return result


def verify_sources(root):
    root = root.resolve(strict=True)
    recipe = large.load("report_sources", HERE / "generate.py")
    hashes = json.loads((HERE / "source-sha256.json").read_bytes())
    keys(hashes, recipe.MODES)
    for mode in recipe.MODES:
        pieces = recipe.render(root, mode)
        keys(hashes[mode], recipe.UNITS)
        for name, source in pieces.items():
            line, body = source.split("\n", 1)
            path = root / "gcc" / (name + ".cc")
            need(line == f'#line 1 "{path}"', "wrong source marker")
            need(sha256(body.encode()).hexdigest() == hashes[mode][name], "changed generated source")
    fold = large.load("report_fold", large.PILOT.parent / "foldreuse/generate.py")
    need(sha256(fold.generate(root, "lean")).hexdigest() ==
         "2483386d6d2e66f2c68d00d5cb35ba647b49af8e4551e18c0e22d2aad0f0a1ef",
         "different folding frontend")


def read(name):
    return json.loads((DATA / (name + ".json")).read_bytes())


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, help="also regenerate all 35 backend sources")
    args = cli.parse_args()
    if args.source:
        verify_sources(args.source)
        print("verified 35 backend sources and one C++ frontend")
    report = validate(read("large"), read("check"), read("audit"))
    print("verified 29 native cases, 29 cross-compiler audits and 4 paired timings")
    for case, metrics in report.items():
        for key, row in metrics.items():
            print(case, key, f'{row["base_seconds"]:.5f} -> {row["trial_seconds"]:.5f} s',
                  f'{row["saved_percent"]:.4f}% saved', f'{row["faster"]}/{row["pairs"]}')
