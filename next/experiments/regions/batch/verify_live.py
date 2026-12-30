#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check every fresh-control series and summarize only matched header states."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
try:
    from verify_regions import (FILES, check_sha, digests, fields, file_hash,
                                integer, load, need, recipe, validate)
finally:
    sys.path.pop(0)

STATES = (311, 317, 421, 597, 311)
MODES = ("original", "shared")
ARCHIVES = {
    "mac": ("assembly", "29bf7d9c89ad6255cdbefaa2826cd220c83703787713a4d1374854e2c59dd61c"),
    "amd": ("object", "9baf50e4b2f91c3d48ee8e5c909f937d99dc029378c8d4a898bc187f918a2658"),
}


def command_info(d, source=None, images=None, commands=None):
    check_sha(d["cwd"], "working directory")
    roles = ["base", "trace"]
    if d["kind"] == "object":
        roles += ["base_cc1plus", "trace_cc1plus"]
    digests(d["images"], roles, "images")
    need(d["images"][roles[-2]] != d["images"][roles[-1]], "identical compiler frontends")
    digests(d["inputs"], FILES, "Qt inputs")
    need(len(set(d["inputs"].values())) == 4, "duplicate source")
    fields(d["commands"], FILES, "commands")
    unique = set()
    for name, record in d["commands"].items():
        digests(record, ("base", "trial"), "commands")
        unique.update(record.values())
        if commands is not None:
            need(all(digest == commands[name][key] for key, digest in record.items()), "wrong command")
    need(len(unique) == 8, "duplicate command")
    if source is not None:
        need(d["inputs"] == {n: file_hash(source/n) for n in FILES}, "different source")
    if images is not None:
        need(d["images"] == images, "different compiler image")


def version(row, v):
    fields(row, ("amount", "lookup_ns", "inspection_ns", "get_checks", "candidate_ns", "outputs"), "row")
    for k in ("amount", "lookup_ns", "candidate_ns"):
        integer(row[k], k)
    integer(row["inspection_ns"], "inspection", 0 if not v else 1)
    integer(row["get_checks"], "get inspections", 0)
    need(row["amount"] == STATES[v] and row["inspection_ns"] <= row["lookup_ns"], "state or clock")
    need(row["get_checks"] == (0 if v == 0 else 4 if v == 4 else 3), "inspection count")
    need(bool(row["inspection_ns"]) == bool(row["get_checks"]), "inspection clock")
    outputs = row["outputs"]
    need(type(outputs) is list and len(outputs) == 4, "incomplete state")
    for i, out in enumerate(outputs):
        fields(out, ("decision", "publish_ns", "trace_ns", "control_ns", "fill_checks", "output", "deps"),
               "command result")
        decision = "exact" if v == 4 else "miss" if not v or not i else "skipped"
        need(out["decision"] == decision, "wrong decision")
        integer(out["publish_ns"], "publication time")
        integer(out["control_ns"], "control time")
        integer(out["trace_ns"], "trace time", 0)
        integer(out["fill_checks"], "fill inspections", 0)
        need((out["trace_ns"] > 0) == (decision == "miss") and out["trace_ns"] <= out["publish_ns"]
             and out["fill_checks"] == int(decision == "miss"), "miss or fill mismatch")
        check_sha(out["output"], "output")
        check_sha(out["deps"], "dependencies")
    need(row["get_checks"] + sum(x["fill_checks"] for x in outputs) == 4, "missing or duplicate check")
    need(row["candidate_ns"] == row["lookup_ns"] + sum(x["publish_ns"] for x in outputs),
         "inconsistent total")
    return [(out["output"], out["deps"]) for out in outputs]


def compare(pairs):
    result = {"pairs": len(pairs)}
    def value(row, metric):
        if metric == "trace_ns":
            return sum(out["trace_ns"] for out in row["outputs"])
        return row[metric]
    for metric in ("candidate_ns", "lookup_ns", "inspection_ns", "trace_ns"):
        a, b = zip(*((value(old, metric), value(new, metric)) for old, new in pairs))
        record = dict(original_ns=median(a), shared_ns=median(b),
                      paired_saving_ns=median(x-y for x, y in zip(a, b)),
                      shared_faster=sum(y < x for x, y in zip(a, b)))
        if all(a):
            record["shared_over_original"] = median(y/x for x, y in zip(a, b))
        result[metric] = record
    return result


def verify(d, **local):
    fields(d, ("schema", "scope", "kind", "pairs", "scripts", "series", "images",
               "commands", "inputs", "cwd"), "live report")
    integer(d["schema"], "schema")
    integer(d["pairs"], "pairs")
    need(d["schema"] == 1 and d["scope"] == "direct.get+publish" and d["kind"] in ("assembly", "object"),
         "unexpected trial")
    need(1 <= d["pairs"] <= 6 and type(d["series"]) is list and len(d["series"]) == 2*d["pairs"],
         "incomplete series")
    paths = (HERE/"live.py", HERE/"shared.py", ROOT/"trial.py", ROOT/"store.py", ROOT/"direct.py")
    need(d["scripts"] == {p.name: file_hash(p) for p in paths}, "changed implementation")
    command_info(d, **local)
    first = None
    pairs = [[] for _ in STATES]
    for i, series in enumerate(d["series"]):
        fields(series, ("mode", "versions"), "series")
        need(series["mode"] == MODES[(i % 2) ^ ((i // 2) % 2)], "wrong series order")
        rows = series["versions"]
        need(type(rows) is list and len(rows) == len(STATES), "wrong state count")
        products = [version(r, v) for v, r in enumerate(rows)]
        if first is None:
            first = products
            need(first[-1] == first[0] and all(r[1:] == first[0][1:] for r in first), "changed reused output")
            need(len({out for r in first for out, _ in r}) == 7 and
                 len({dep for _, dep in first[0]}) == 4 and all(r[0][1] == first[0][0][1] for r in first),
                 "unexpected products or dependencies")
        need(first == products, "products differ across matching command states")
        if i % 2:
            previous = d["series"][i-1]["versions"]
            for group, p, q in zip(pairs, previous, rows):
                group.append((p, q) if series["mode"] == "shared" else (q, p))
    return dict(fresh_controls=len(d["series"])*20, traced_fills=len(d["series"])*7,
                initial=compare(pairs[0]), new_headers=compare(sum(pairs[1:4], [])),
                by_amount={str(STATES[i]): compare(pairs[i]) for i in (1, 2, 3)},
                return_header=compare(pairs[4]))


def verify_archive(report, parent, kind):
    validate(parent)
    need(parent["direct"] and parent["kind"] == kind, "wrong direct report")
    result = verify(report, images=parent["images"], commands=parent["commands"])
    need(report["kind"] == kind and report["pairs"] == 2, "unexpected archive design")
    need(report["inputs"] == parent["inputs"], "archive source mismatch")
    for name in ("trial.py", "store.py", "direct.py"):
        need(report["scripts"][name] == parent["scripts"][name], "archive script mismatch")
    for row, baseline in zip(report["series"][0]["versions"], parent["rows"]):
        for out, base in zip(row["outputs"], baseline):
            need(out["deps"] == base["deps"], "archive depfile mismatch")
            # Absolute working directories can appear in debug information.
            if report["cwd"] == parent["cwd"]:
                need(out["output"] == base["output"], "archive product mismatch")
    return result


def archives():
    results = {}
    inputs = None
    for tag, (kind, pin) in ARCHIVES.items():
        d = load(HERE/"results"/(tag + "-live.json"), pin)
        parent = load(ROOT/"results"/(tag + "-direct.json"))
        results[tag] = verify_archive(d, parent, kind)
        need(inputs is None or inputs == d["inputs"], "different Qt inputs across hosts")
        inputs = d["inputs"]
    return results


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path, nargs="?")
    cli.add_argument("--archives", action="store_true",
                     help="check the two pinned reports against their parent direct trials")
    for key in ("source", "control", "traced", "control-cc1plus", "traced-cc1plus", "sysroot", "private"):
        cli.add_argument("--" + key, type=Path)
    a = cli.parse_args()
    try:
        if a.archives:
            need(not any(x for k, x in vars(a).items() if k != "archives"),
                 "--archives verifies only the bundled reports")
            print(json.dumps(archives(), indent=2))
            return
        local = dict(source=a.source)
        if any((a.control, a.traced, a.sysroot, a.private, a.control_cc1plus, a.traced_cc1plus)):
            need(a.control and a.traced, "both compilers required")
            binaries = dict(base=a.control, trace=a.traced)
            if not a.sysroot:
                need(a.control_cc1plus and a.traced_cc1plus, "need both cc1plus images")
                binaries.update(base_cc1plus=a.control_cc1plus, trace_cc1plus=a.traced_cc1plus)
            else:
                need(not (a.control_cc1plus or a.traced_cc1plus), "unexpected cc1plus arguments")
            local["images"] = {k: file_hash(p) for k, p in binaries.items()}
            local["commands"] = recipe(a.control.resolve(), a.traced.resolve(),
                                       a.sysroot and a.sysroot.resolve(), a.private and a.private.resolve())
        print(json.dumps(verify(load(a.report or HERE/"results/mac-live.json"), **local), indent=2))
    except (OSError, ValueError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
