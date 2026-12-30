#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the exported report without compiler binaries, source trees or private entries."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
import re

import wide
from native import HEX, PINS, digest, need

AFTER = "1257b307974e01c13e35dd3738a7c6bff9fec6d9b1102b800e32aba31ef1b4eb"
EMPTY = digest(b"")
STAGES = ("lookup_ns", "restore_ns", "rebuild_ns", "store_ns")
# The archived Mac pass predates the correction of the four-file ELF
# expectation in native.measure. This runner never calls that function.
MAC_HELPER = "a89d0675268c02087a90e760d9c1a498f0a6657b1b1dc2fce21d9d722b695662"


def validate(data, source=None, sysroot=None):
    need(data["format"] == 1 and data["target"] == 47 and data["cmake"] == wide.CMAKE, "target")
    need("/" not in json.dumps(data), "private path in result")
    helpers = {digest(Path(wide.native.__file__).read_bytes())}
    if data["kind"] == "assembly":
        helpers.add(MAC_HELPER)
    need(data["script"] == digest(Path(wide.__file__).read_bytes()) and
         data["native"] in helpers, "script digest")
    images = data["images"]
    need(all(HEX.fullmatch(s) for s in images.values()) and images["base"]!=images["trace"], "image identity")
    if data["kind"] == "object":
        need(set(images) == {"base","trace","base_cc1plus","trace_cc1plus","assembler"} and
             images["base_cc1plus"]!=images["trace_cc1plus"], "native compiler identity")
    else:
        need(data["kind"] == "assembly" and set(images) == {"base","trace"}, "cross compiler identity")
    need(data["header"] == [PINS["header"], AFTER], "selected header")
    need(data["mkspec"] is None or HEX.fullmatch(data["mkspec"]), "mkspec")
    need(set(data["config"]) == {Path(s).name for s in wide.HEADERS} and
         all(HEX.fullmatch(x) for x in data["config"].values()) and
         data["config"]["qtcore-config.h"] == PINS["header"], "header inventory")
    inv = data["inventory"]
    need(len(inv) == 129 and inv["permissions"] == ["qtcore-config.h", 1], "configuration flags")
    need(all(h in data["config"] and v in (1,-1) for h,v in inv.values()), "literal definitions")
    rows, skipped = data["rows"], data["skipped"]
    all_names = set(rows) | set(skipped)
    need(len(all_names) == 47 and not set(rows).intersection(skipped) and wide.MOC in all_names
         and "sharedmemory_unix.cpp" in all_names and "sharedmemory_qt.cpp" not in all_names
         and "probe.cpp" not in all_names, "Unix sources")
    need(all(reason in ("no-compatible-autogen","missing-source") for reason in skipped.values()),
         "unclassified exclusion")
    need(all(re.fullmatch(r"[a-z0-9_]+\.cpp", name) for name in all_names), "unexpected source name")
    need(len({r["action"] for r in rows.values()}) == len(rows), "repeated command")
    need(Counter(r["first"] for r in rows.values()) ==
         Counter(i%2==0 for i in range(len(rows))), "unbalanced order")
    if source is not None:
        paths = wide.inventory(source)
        need({p.name for p in paths} == all_names-{wide.MOC}, "different library")
        for p in paths:
            if p.name in rows:
                need(digest(p.read_bytes()) == rows[p.name]["source"], "different unit")
    if sysroot is not None:
        need(wide.definitions(sysroot/wide.QT) == (inv,data["config"]), "different Qt configuration")
    for name, row in rows.items():
        need(HEX.fullmatch(row["source"]) and HEX.fullmatch(row["action"]), "source identity")
        if name in PINS["units"]:
            need(row["source"] == PINS["units"][name]["source"], "original command changed")
        need(all(re.fullmatch(r"[a-zA-Z0-9_]+", k) and re.fullmatch(r"[dunx]+", seq)
                 for k,seq in row["features"].items()), "macro event grammar")
        old, now = row["initial"], row["final"]
        need(now == row["reference"], "edited result not confirmed")
        for item in (old,now):
            need(item["status"] in (0,1) and HEX.fullmatch(item["diagnostics"]), "status")
            for key in ("output","deps"):
                need((item["status"] and item[key] is None) or HEX.fullmatch(item[key]), "product")
        need((row["baseline"] == "clean") == (not old["status"] and old["diagnostics"] == EMPTY),
             "baseline classification")
        need(row["decision"] == row["rule"], "decision")
        hit = row["decision"] == "candidate"
        seq = row["features"].get(wide.PERM,"")
        if hit:
            need(row["baseline"] == "clean" and seq == "d" and old == now, "unverified hit")
        if row["decision"] == "visit-count":
            need(seq.count("d") >= 2, "unconfirmed repeat")
        if row["baseline"] != "clean":
            need(row["decision"] == row["baseline"], "diagnostic bypass")
        need(all(type(row[k]) is int and row[k] >= 0 for k in
                 (*STAGES,"control_ns","seed_ns","fill_ns","total_ns")), "duration")
        need(min(row["control_ns"],row["lookup_ns"],row["seed_ns"]) > 0 and
             (row["restore_ns"]>0) == hit and (row["rebuild_ns"]>0) != hit and
             (not hit or not row["store_ns"]) and
             row["total_ns"] == sum(row[k] for k in STAGES), "timing components")
    need(data["summary"] == wide.summary(rows), "summary")
    need(data["features"] == wide.stats(rows, inv), "feature counts")
    need(sum(data["summary"]["rules"].values()) == data["summary"]["clean"], "denominator")


def show(d):
    print(d["kind"],d["summary"])
    print("not attempted", d["skipped"])
    print("baseline refusals", {n:r["baseline"] for n,r in d["rows"].items() if r["baseline"]!="clean"})
    print("permissions", d["features"]["permissions"])
    extras = set(d["features"])-set(d["inventory"])
    print("other names outside pinned inventory",len(extras))
    print("129 flags", {k:sum(d["features"][f][k] for f in d["inventory"])
                         for k in d["features"]["permissions"]})


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    p.add_argument("--source", type=Path)
    p.add_argument("--sysroot", type=Path)
    a = p.parse_args()
    data = json.loads(gzip.decompress(a.report.read_bytes()))
    validate(data,a.source,a.sysroot)
    show(data)
