#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify exported results without accessing any private cache or compiler."""
from argparse import ArgumentParser
import json
from pathlib import Path

from native import HERE, PINS, HEX, digest, need, trial

AFTER = "1257b307974e01c13e35dd3738a7c6bff9fec6d9b1102b800e32aba31ef1b4eb"
STAGES = ("lookup_ns", "restore_ns", "rebuild_ns", "store_ns")


def positive(n):
    return type(n) is int and n > 0


def validate(data):
    mode = data["mode"]
    need(data["format"] == 1 and mode in ("run", "restart"), "unknown record")
    need("/" not in json.dumps(data), "path in public result")
    scripts = {p:digest((HERE/p).read_bytes()) for p in ("native.py", mode+".py")}
    need(data["scripts"] == scripts, "changed scripts")
    context = data["context"]
    units = [Path(p).name for p in trial.FILES]
    need(context["sources"] == {k:v["source"] for k,v in PINS["units"].items()},
         "unknown source")
    need(set(context["actions"]) == set(units) and len(set(context["actions"].values())) == 4
         and all(HEX.fullmatch(x) for x in context["actions"].values()), "command identities")
    images = context["images"]
    need(images["trace"] != images["base"] and all(HEX.fullmatch(v) for v in images.values()),
         "independent compilers")
    if context["kind"] == "object":
        need(set(images) == {"base", "trace", "base_cc1plus", "trace_cc1plus", "assembler"}
             and images["base_cc1plus"] != images["trace_cc1plus"], "native toolchain")
    else:
        need(context["kind"] == "assembly" and set(images) == {"base", "trace"}, "wrong target")
    a, b = data["passes"]
    need(a["header"] == [PINS["header"], AFTER] and b["header"] == a["header"][::-1],
         "unexpected configuration transitions")
    need(a["order"] == ["base","trial"] and b["order"] == ["trial","base"]
         and a["sources"] == units and b["sources"] == units[::-1], "pass order")
    for sample in (a,b):
        rows = sample["rows"]
        need(set(rows) == set(units), "missing unit")
        for name, row in rows.items():
            t = row["trial"]
            adm = name != "imagecontainer.cpp"
            expected = ("d", 1, "candidate") if adm else ("ddu", 2, "visit-count")
            need((row["sequence"],row["visits"],row["reason"]) == expected
                 and t["decision"] == row["reason"], "decision or history")
            need(row["base_result"] == row["trial_result"], "mismatched products")
            for key in ("base_result", "before"):
                need(len(row[key]) == 2 and all(HEX.fullmatch(v) for v in row[key]), "missing hashes")
            changed = not adm and context["kind"] == "assembly"
            need(row["before"][1] == row["base_result"][1] and
                 (row["before"][0] != row["base_result"][0]) == changed, "unexpected effect")
            need(all(positive(row[k]) for k in ("base_ns","compile_ns","store_ns")), "baseline timing")
            need(positive(t["lookup_ns"]) and all(type(t[k]) is int and t[k] >= 0 for k in STAGES)
                 and positive(t["restore_ns"]) == adm and positive(t["rebuild_ns"]) != adm
                 and positive(t["store_ns"]) != adm and
                 t["total_ns"] == sum(t[k] for k in STAGES), "stage accounting")
        totals = sample["totals"]
        for k in (*STAGES,"total_ns"):
            need(totals[k] == sum(row["trial"][k] for row in rows.values()), "candidate totals")
        need(totals["base_ns"] == sum(row["base_ns"] for row in rows.values()), "reference total")
        if mode == "restart":
            need(positive(sample["worker_setup_ns"]) and positive(sample["reload_ns"]) and
                 sample["including_setup_ns"] == sample["worker_setup_ns"] +
                 sample["reload_ns"] + totals["total_ns"], "restart accounting")
    for name in units:
        before, after = a["rows"][name], b["rows"][name]
        need(before["before"] == after["base_result"] and after["before"] == before["base_result"],
             "different outputs for same version")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("reports", type=Path, nargs="+")
    for p in cli.parse_args().reports:
        data = json.loads(p.read_bytes())
        validate(data)
        print(data["context"]["kind"], data["mode"], "OK")
        for sample in data["passes"]:
            times = sample["totals"]
            print("seconds", {n:round(v/1e9, 6) for n,v in times.items()},
                  *([f'with setup {sample["including_setup_ns"]/1e9:.6f}'] if data["mode"] == "restart" else []))
