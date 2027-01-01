#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check cache accounting, command coverage and independent control fingerprints."""
from argparse import ArgumentParser
import json
from pathlib import Path
import re
from statistics import median

N = 47
FRONTEND = "ab9964d15bd4456932677cda84ece4db71acb7e898d151610fdbc2aab0d1413c"
MODES = ("off", "auto", "preprocess")
EDITS = ("body", "touch", "comment", "datestring", "datestring-token",
         "filesystemwatcher-token", "permissions-token", "itemmodel")
TOP = {"format", "compiler", "driver", "version", "settings", "jobs", "pairs",
       "edits", "changed", "records"}
FIELDS = {"mode", "edit", "edges", "output", "wall_ns", "cpu_ns", "counters"}


def need(value, reason):
    if not value:
        raise ValueError(reason)


def pin(s):
    return type(s) is str and re.fullmatch(r"[0-9a-f]{64}", s) and s != "0"*64


def edits(names):
    return (type(names) is list and bool(names) and len(names) == len(set(names)) and
            set(names) <= set(EDITS) and ("body" not in names or names[0] == "body"))


def policies(version):
    need(type(version) is int and version in (1, 2), "unknown schedule")
    return MODES if version == 1 else (*MODES, "adaptive")


def order(i, version=1):
    base = policies(version)
    k = (i//2) % len(base)
    modes = base[k:] + base[:k]
    return modes if i%2 == 0 else modes[::-1]


def step(record, edit, mode):
    n = 1 if edit == "body" else N
    need(set(record) == FIELDS and record["edit"] == edit and record["mode"] == mode
         and type(record["edges"]) is int and record["edges"] == n and pin(record["output"])
         and all(type(record[k]) is int and 0 < record[k] < 2**63 for k in ("cpu_ns", "wall_ns")),
         "invalid timing or edge count")
    counts = record["counters"]
    need(type(counts) is list and len(counts) == 3 and all(type(v) is int and 0 <= v <= n for v in counts)
         and sum(counts) == (0 if mode == "off" else n)
         and (mode != "auto" or counts[1] == 0), "invalid cache counts")
    if mode != "off":
        if edit in ("cold", "body"):
            need(counts[2] == n, "incomplete cold cache or body edit")
        if edit == "touch":
            need(counts[2] == 0, "missing warm control")


def validate(doc, names, jobs, pairs):
    need(set(doc) == TOP and policies(doc["format"])
         and doc["compiler"] == FRONTEND and pin(doc["driver"]) and pin(doc["settings"])
         and re.fullmatch(r"ccache version [0-9]+(?:[.][0-9]+)+", doc["version"])
         and doc["edits"] == names and edits(names) and type(doc["jobs"]) is int
         and 1 <= doc["jobs"] == jobs <= 12 and type(doc["pairs"]) is int
         and doc["pairs"] == pairs and pairs in (1, 2, 6), "different experiment")
    cases = ["cold", *names]
    scheduled = [(name, mode) for i in range(pairs) for name in cases for mode in order(i, doc["format"])]
    need(type(doc["records"]) is list and set(doc["changed"]) == set(cases), "missing trial")
    products = {}
    for record, (name, mode) in zip(doc["records"], scheduled, strict=True):
        step(record, name, mode)
        result = products.setdefault(name, record["output"])
        n = doc["changed"][name]
        need(record["output"] == result and type(n) is int and 0 <= n <= record["edges"]
             and (mode == "off" or n <= record["counters"][2]), "unexpected restore")
        if name in ("touch", "cold"):
            need(n == 0 and result == products["cold"], "bad baseline")
        if name.endswith("-token") or name == "body":
            need(n > 0 and result != products["cold"], "inactive edit")


def summary(doc):
    for name in ["cold", *doc["edits"]]:
        grouped = [[r for r in doc["records"] if r["edit"] == name and r["mode"] == m]
                   for m in policies(doc["format"])]
        totals = [round(median(r["wall_ns"] for r in series)/1e9, 4) for series in grouped]
        speed = [round(median(a["wall_ns"]/b["wall_ns"] for a,b in zip(series, grouped[-1], strict=True)), 4)
                 for series in grouped[:-1]]
        misses = [sorted({r["counters"][2] for r in series}) for series in grouped[1:]]
        print(name, "changed", doc["changed"][name], "wall", totals,
              "misses", misses, "speedup", speed)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path)
    cli.add_argument("--jobs", type=int, required=True)
    cli.add_argument("--pairs", type=int, required=True)
    cli.add_argument("--edits", nargs="+", choices=EDITS, required=True)
    args = cli.parse_args()
    data = json.loads(args.report.read_bytes())
    validate(data, args.edits, args.jobs, args.pairs)
    summary(data)
