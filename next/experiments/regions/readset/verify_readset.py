#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recompute matched direct.get/put times without loading the native library."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
try:
    from verify_regions import (FILES, check_sha, digests, fields, file_hash, integer,
                                load, need, validate)
finally:
    sys.path.pop(0)

STEPS = ("initial", "header", "restore", "body3", "body5", "return3")
DECISIONS = (("miss",)*4, ("miss",) + ("skipped",)*3, ("exact",)*4,
             ("miss",), ("miss",), ("exact",))
ARMS = ("original", "readset")


def inspect_context(d, parent):
    fields(d, ("schema", "kind", "rounds", "scripts", "inputs", "images", "commands", "cwd", "rows"),
           "readset")
    integer(d["schema"], "schema")
    integer(d["rounds"], "rounds")
    need(d["schema"] == 1 and d["rounds"] in range(2, 33, 2), "schema or rounds")
    check_sha(d["cwd"], "cwd")
    roles = ["base", "trace"]
    need(d["kind"] in ("assembly", "object"), "kind")
    if d["kind"] == "object":
        roles += ["base_cc1plus", "trace_cc1plus"]
    digests(d["images"], roles, "images")
    need(d["images"][roles[-2]] != d["images"][roles[-1]], "frontend images")
    digests(d["inputs"], FILES, "sources")
    need(len(set(d["inputs"].values())) == 4, "duplicate sources")
    files = (HERE/"scan.c", HERE/"checks.py", HERE/"measure.py",
             ROOT/"trial.py", ROOT/"store.py", ROOT/"direct.py")
    need(d["scripts"] == {p.name: file_hash(p) for p in files}, "changed implementation")
    fields(d["commands"], FILES, "commands")
    commands = set()
    for row in d["commands"].values():
        digests(row, ("base", "trial"), "command")
        commands.update(row.values())
    need(len(commands) == 8, "duplicate command")
    if parent is not None:
        validate(parent)
        need(parent["direct"] and all(d[k] == parent[k] for k in ("kind", "inputs", "images")),
             "different parent")
        for name, record in d["commands"].items():
            need(all(value == parent["commands"][name][k] for k, value in record.items()),
                 "different parent command")


def verify_sample(sample, i, expected):
    fields(sample, ("order", *ARMS), "paired sample")
    need(sample["order"] == list(ARMS[::1 if i % 2 == 0 else -1]), "sample order")
    for arm in ARMS:
        row = sample[arm]
        fields(row, ("get_ns", "put_ns", "inspect_ns", "checks"), "timing")
        for k in row:
            integer(row[k], k, 0 if k == "put_ns" else 1)
        need((row["put_ns"] > 0) == ("miss" in expected), "missing or extra insertion")
        need(row["checks"] == len(expected), "missing or extra check")
        need(row["inspect_ns"] <= row["get_ns"] + row["put_ns"], "inconsistent times")


def compare(rows):
    answer = {"pairs": len(rows)}
    for key in ("total", "get_ns", "put_ns", "inspect_ns"):
        def elapsed(row):
            return row["get_ns"] + row["put_ns"] if key == "total" else row[key]
        old, new = zip(*((elapsed(r["original"]), elapsed(r["readset"])) for r in rows))
        record = dict(original_ms=median(old)/1e6, readset_ms=median(new)/1e6,
                      saving_ms=median(a-b for a,b in zip(old, new))/1e6,
                      wins=sum(a>b for a,b in zip(old, new)))
        if all(old):
            record["paired_ratio"] = median(b/a for a,b in zip(old, new))
        answer[key] = record
    return answer


def verify(d, parent=None):
    inspect_context(d, parent)
    rows = d["rows"]
    need(type(rows) is list and len(rows) == len(STEPS), "incomplete trial")
    if parent is not None:
        baseline = parent["rows"][:2] + parent["rows"][-1:] + [[x] for x in parent["edits"]]
    products = []
    for v, (row, expected) in enumerate(zip(rows, DECISIONS)):
        fields(row, ("step", "results", "samples"), "state")
        need(row["step"] == STEPS[v], "wrong state")
        samples = row["samples"]
        need(type(samples) is list and len(samples) == d["rounds"], "missing pairs")
        for i, sample in enumerate(samples):
            verify_sample(sample, i, expected)
        results = row["results"]
        need(type(results) is list and len(results) == len(expected), "wrong command count")
        products.append([])
        for i, (result, decision) in enumerate(zip(results, expected)):
            fields(result, ("decision", "output", "deps"), "result")
            need(result["decision"] == decision, "decision mismatch")
            for k in ("output", "deps"):
                check_sha(result[k], k)
            if parent is not None:
                reference = baseline[v][i]
                need(reference["deps"] == result["deps"], "different parent dependencies")
                if parent["cwd"] == d["cwd"]:
                    need(reference["output"] == result["output"], "different parent product")
            products[-1].append((result["output"], result["deps"]))
    first, header, back, x, y, repeat = products
    need(first == back and first[1:] == header[1:] and x == repeat, "changed reused result")
    need(len({out for r in products for out, _ in r}) == 7, "unexpected output identity")
    need(len({dep for _, dep in first}) == 4 and
         all(dep == first[i][1] for r in products for i, (_, dep) in enumerate(r)), "depfile mismatch")
    by_step = {row["step"]: compare(row["samples"]) for row in rows}
    return dict(controls=15, traced=7, new_bodies=compare(rows[3]["samples"] + rows[4]["samples"]),
                by_step=by_step)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path, nargs="?")
    cli.add_argument("--parent", type=Path)
    opts = cli.parse_args()
    try:
        parent = opts.parent or (ROOT/"results/mac-direct.json" if not opts.report else None)
        print(json.dumps(verify(load(opts.report or HERE/"results/mac.json"),
                                load(parent) if parent else None), indent=2))
    except (OSError, ValueError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
