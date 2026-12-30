#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate artifact identities, byte comparisons and timing totals."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path

from run import STAGES, pins, summary
from slots import AFTER, BEFORE, HEX, PINS, digest, need, wide


def validate(data, source=None):
    need(data["format"] == 1 and data["target"] == 47 and data["switch"] == "datestring"
         and data["header"] == [BEFORE,AFTER], "unrecognized header transition")
    need("/" not in json.dumps(data), "private path in report")
    ctx = data["context"]
    need(ctx["scripts"] == pins(), "source digest")
    images = ctx["images"]
    need(all(HEX.fullmatch(v) for v in images.values()) and images["trace"] != images["base"],
         "tool identity")
    if ctx["kind"] == "object":
        need(set(images) == {"base","trace","base_cc1plus","trace_cc1plus","assembler"}
             and images["base_cc1plus"] != images["trace_cc1plus"], "native frontends")
    else:
        need(ctx["kind"] == "assembly" and set(images) == {"base","trace"}, "target")
    rows = data["rows"]
    names = set(rows) | set(ctx["skipped"])
    need(rows and len(names) == 47 and not set(rows).intersection(ctx["skipped"]) and
         wide.MOC in names and "sharedmemory_unix.cpp" in names and "sharedmemory_qt.cpp" not in names
         and "probe.cpp" not in names, "Unix target size")
    need(set(ctx["actions"]) == set(ctx["sources"]) == set(rows) and
         len(set(ctx["actions"].values())) == len(rows), "action count")
    need(all(HEX.fullmatch(v) for k in ("actions","sources") for v in ctx[k].values()), "input hashes")
    for filename, row in PINS["units"].items():
        need(ctx["sources"][filename]==row["source"], "original Qt Creator input")
    if source is not None:
        explicit = wide.inventory(source)
        need({s.name for s in explicit}|{wide.MOC} == names, "different source list")
        for src in explicit:
            if src.name in rows:
                need(digest(src.read_bytes()) == ctx["sources"][src.name], "input mismatch")
    need(sum(r["first"] for r in rows.values())==(len(rows)+1)//2, "pass order")
    for row in rows.values():
        need(row["initial"]==row["initial_control"] and row["final"]==row["reference"],
             "control mismatch")
        for name in ("initial","final"):
            state = row[name]
            need(state["status"] in (0,1) and HEX.fullmatch(state["diagnostics"]), "compiler outcome")
            for key in ("output","deps"):
                need((state[key] is None and state["status"]) or HEX.fullmatch(state[key]), "product hash")
        hit = row["decision"] == "candidate"
        need(row["decision"] == row["rule"], "unexpected late decision")
        if hit:
            need(row["initial"]["status"]==0 and row["initial"]["diagnostics"]==digest(b"") and
                 row["sequence"] == "d" and row["visits"] == 1 and row["initial"] == row["final"],
                 "unauthorized hit")
        if row["decision"] == "visit-count":
            need(row["visits"] != 1, "inconsistent visit count")
        if row["decision"] == "observed":
            need("u" in row["sequence"] or "n" in row["sequence"], "unobserved read")
        need(all(type(row[k]) is int and row[k]>=0 for k in
                 (*STAGES,"total_ns","compile_ns","fill_ns","control_ns")), "invalid times")
        need(sum(row[k] for k in STAGES)==row["total_ns"] and
             min(row[k] for k in ("lookup_ns","compile_ns","control_ns","fill_ns"))>0 and
             (row["rebuild_ns"]>0)!=hit and (row["publish_ns"]>0)!=hit and
             (row["restore_ns"]>0)==hit, "incorrect stage times")
    need(data["summary"] == summary(rows), "result counts")
    need(min(data[k] for k in ("reload_ns","setup_ns","blobs","blob_bytes"))>0 and
         data["with_setup_ns"] == data["summary"]["times"]["total_ns"]+data["reload_ns"]+data["setup_ns"],
         "startup and private contents")


if __name__ == "__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    p.add_argument("--source",type=Path)
    args=p.parse_args()
    data=json.loads(gzip.decompress(args.report.read_bytes()))
    validate(data,args.source)
    print(data["context"]["kind"],data["summary"])
    print("excluded",data["context"]["skipped"],"with setup",data["with_setup_ns"]/1e9)
