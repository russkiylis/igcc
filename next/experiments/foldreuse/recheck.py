#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the complete stress report locally and print only aggregate counts."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import audit


def need(ok, what):
    if not ok:
        raise ValueError(what)


def check_overflow(row):
    """The large straight-line function must exercise all three fallback paths."""
    need(row["status"] == 0 and len(set(row["diagnostics"])) == 1,
         "igcc/spill.C must compile with matching diagnostics")
    c = row["counts"]
    for key in ("gets", "puts", "visits"):
        need(c[key] > 0 and 2 * c["spilled_" + key] > c[key],
             ("insufficient fallback coverage in igcc/spill.C", key))


def verify(data, cases, images=None, timing=None):
    need(set(data) == {"images", "gnu", "stress", "qt"}, "required the full --stress report")
    recorded = data["images"]
    need(len(recorded) == len(set(recorded)) == 3 and all(map(audit.qt.digest, recorded)),
         "image fingerprints")
    if images:
        need(recorded == [audit.qt.cc.digest(p) for p in images], "image changed")
    if timing:
        audit.qt.verify(timing)
        need(timing["images"] == recorded[:2] and timing["group"] == "all", "timed images")
    gnu = audit.corpus(None, cases)
    summary = {}
    for suite, inputs in (("gnu", gnu), ("stress", audit.stress(gnu)), ("qt", audit.qt.CASES)):
        group = data[suite]
        need(set(inputs) == set(group["results"]), (suite, "coverage"))
        stats, total = Counter(), Counter()
        for key, expected in inputs.items():
            row = group["results"][key]
            if suite == "qt":
                source = audit.qt.MANIFEST["hashes"][expected]
                if timing:
                    need(timing["products"][key] == [row["diagnostics"][0], row["asm"], row["dep"]],
                         (key, "different product in timing"))
            else:
                source = sha256(expected[0]).hexdigest()
                need(row["flags"] == expected[1], (key, "flags"))
            need(row["source"] == source, (key, "input"))
            rc = row["status"]
            need(type(rc) is int and rc in (0, 1) and (not rc or suite == "gnu"),
                 (key, "exit status"))
            need(audit.qt.digest(row["dep"]) and
                 ((rc and row["asm"] is None) or audit.qt.digest(row["asm"])), (key, "product"))
            diag, observed = row["diagnostics"], row["observed"]
            need(len(diag) == 3 and all(map(audit.qt.digest, diag + observed))
                 and set(diag) <= set(observed), (key, "diagnostics"))
            stats["exact" if len(set(diag)) == 1 else "variant"] += 1
            stats["rejected" if rc else "compiled"] += 1
            c = row["counts"]
            need(set(c) == set(audit.NAMES) and all(type(x) is int and x >= 0 for x in c.values()),
                 (key, "counter schema"))
            for field, limit in (("hits", "gets"), ("spilled_gets", "gets"), ("spilled_puts", "puts"),
                                 ("nested", "walks"), ("duplicates", "visits"), ("spilled_visits", "visits")):
                need(c[field] <= c[limit], (key, field))
            if key == "igcc/spill.C":
                check_overflow(row)
            total.update(c)
        need(group["stats"] == dict(stats) and group["counts"] == dict(total), (suite, "sum"))
        summary[suite] = dict(stats=dict(stats), counts=dict(total))
    return summary


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path)
    cli.add_argument("--cases", type=Path, required=True)
    cli.add_argument("--images", nargs=3, type=Path, metavar=("BASE", "LEAN", "AUDIT"))
    cli.add_argument("--timing", type=Path, help="optional matching direct all-group qtscreen report")
    args = cli.parse_args()
    results = verify(json.loads(args.report.read_bytes()), args.cases, args.images,
                     json.loads(args.timing.read_bytes()) if args.timing else None)
    print(json.dumps(results, sort_keys=True))
