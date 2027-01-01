#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recompute observed timings. No private Qt checkout or build artifacts are needed."""
import json
from pathlib import Path
from statistics import median

import verify_policy as v

HERE = Path(__file__).resolve().parent
EDITS_DRIVER = "7ee0c73c0b15e308f3d252407a0fc589d042a9bac5ff131df1915c1ec6f57a6e"
# File, driver SHA-256, schedule, job count, edits after a cold build.
FULL = ("body", "touch", "comment", "datestring-token", "filesystemwatcher-token",
        "permissions-token", "itemmodel")
SMALL = ("body", "datestring-token", "filesystemwatcher-token")
SAMPLES = (
    ("edits1-j12", "750091465f866caeb5d142ffbfe82af36abeb5e483a57e2dc4e2bf566b48e037", 1, 12, FULL),
    ("edits2-j12", EDITS_DRIVER, 2, 12, FULL),
    ("edits2-j2", EDITS_DRIVER, 2, 2, SMALL),
)
# Observed objects that differ from the unedited build, then preprocessor hits.
OUTCOMES = dict(zip(("cold", *FULL), ((0,0), (1,0), (0,0), (0,47), (3,42),
                                      (1,46), (1,40), (12,0)), strict=True))


def check(data, image, version, jobs, edits):
    v.need(set(data) == v.TOP-{"settings"} and data["compiler"] == v.FRONTEND
           and data["driver"] == image and data["version"] == "ccache version 4.11.2"
           and data["edits"] == list(edits) and data["format"] == version
           and data["jobs"] == jobs and data["pairs"] == 2
           and all(type(data[k]) is int for k in ("format", "jobs", "pairs"))
           and type(data["records"]) is list, "different measurement")
    cases = ["cold", *edits]
    v.need(set(data["changed"]) == set(cases), "incomplete object counts")
    schedule = [(name, mode) for i in range(2) for name in cases for mode in v.order(i, version)]
    for row, (edit, mode) in zip(data["records"], schedule, strict=True):
        v.need(type(row) is list and len(row) == 7 and row[:2] == [mode, edit]
               and all(type(n) is int and 0 <= n < 2**63 for n in row[2:])
               and min(row[2:4]) > 0, "bad order or invalid time")
        changed, hits = OUTCOMES[edit]
        v.need(type(data["changed"][edit]) is int and data["changed"][edit] == changed,
               "changed objects")
        total = 0 if mode == "off" else 1 if edit == "body" else v.N
        direct = total if edit == "touch" else 0
        pp = hits if mode in ("preprocess", "adaptive") else 0
        v.need(row[4:] == [direct, pp, total-direct-pp], "cache accounting")


def read(name):
    return json.loads((HERE/"results"/(name+".json")).read_bytes())


def package():
    doc = read("edits2")
    v.need(set(doc) == {"assets", "installed", "inputs", "driver"}
           and doc["driver"] == EDITS_DRIVER and doc["installed"] == 6 and doc["inputs"] == 10
           and doc["assets"] == {
               "igcc-edits_0.5.1.edits2_amd64.deb":
                   "aa0066fc2fabc71d69babb8768e140bbd900266cd64e62db62fdf065481c9d38",
               "igcc-edits_0.5.1.edits2_amd64_source.tar.xz":
                   "4ac6f4bcce45333594cbc1795b82c73887f32f24454513b87027375b056213c3",
           }, "invalid release metadata")


def show(name, data, modes, cases):
    print(name, *modes, "wall seconds, paired speedup versus auto, CPU seconds")
    for edit in cases:
        pairs = [[r for r in data["records"] if r[:2] == [mode, edit]] for mode in modes]
        def elapsed(i):
            return [f"{median(r[i] for r in group)/1e9:.3f}" for group in pairs]
        speed = median(a[2]/b[2] for a,b in zip(pairs[1], pairs[-1], strict=True))
        print(edit, *elapsed(2), f"{speed:.3f}x", *elapsed(3))


SEQUENCE = ("cold", "body", "filesystemwatcher-token", "comment-token", "datestring-token")


def sequential(data):
    v.need(set(data) == v.TOP-{"pairs","edits","settings"} and data["driver"] == EDITS_DRIVER
           and data["compiler"] == v.FRONTEND and data["version"] == "ccache version 4.11.2"
           and type(data["format"]) is int and data["format"] == 1
           and type(data["jobs"]) is int and data["jobs"] == 12
           and type(data["records"]) is list and set(data["changed"]) == set(SEQUENCE),
           "different edit sequence")
    modes = v.policies(2)
    results = {mode:[0,0] for mode in modes}
    changes = (0,1,0,0,2)
    plan = [(i,mode,k) for i in range(2) for mode in v.order(i,2) for k in range(len(SEQUENCE))]
    for row, (i,mode,k) in zip(data["records"], plan, strict=True):
        name = SEQUENCE[k]
        v.need(type(data["changed"][name]) is int and data["changed"][name] == changes[k]
               and type(row) is list and len(row) == 7 and row[:2] == [mode,name]
               and all(type(n) is int and 0 <= n < 2**63 for n in row[2:])
               and min(row[2:4]) > 0, "incomplete sequence or timing")
        hits = 0
        if mode in ("preprocess", "adaptive"):
            # The body was compiled via dependency mode in the adaptive arm.
            hits = (0,0,46 if mode == "adaptive" else 47,47,43)[k]
        scheduled = 0 if mode == "off" else 1 if k == 1 else v.N
        v.need(row[4:] == [0,hits,scheduled-hits], "unexpected sequence cache counters")
        results[mode][i] += row[2]
    return results


def sequence():
    data = read("series")
    results = sequential(data)
    modes = v.policies(2)
    show("series", data, modes, SEQUENCE)
    print("total including cold build", *[f"{median(results[m])/1e9:.3f}" for m in modes])
    def warm(m):
        cold = [r[2] for r in data["records"] if r[:2] == [m,"cold"]]
        return median(t-c for t,c in zip(results[m], cold, strict=True))/1e9
    print("edits alone", *[f"{warm(m):.3f}" for m in modes])


SDK = ("cold", "mixed", "header", "comment")


def check_sdk(data):
    v.need(set(data) == {"format","archive","compiler","driver","jobs","pairs","edges","changed","records"}
           and data["archive"] == "c359c91f2b4b641b1fb0271384f74734c8ef8438c38f4823ef5fbaa6a18aa9e3"
           and data["driver"] == EDITS_DRIVER and data["compiler"] == v.FRONTEND
           and (data["format"],data["jobs"],data["pairs"]) == (1,6,2)
           and all(type(data[k]) is int for k in ("format","jobs","pairs"))
           and data["edges"] == dict(zip(SDK, (25,22,22,22), strict=True))
           and data["changed"] == dict(zip(SDK, (0,1,1,0), strict=True))
           and all(type(n) is int for k in ("edges","changed") for n in data[k].values())
           and type(data["records"]) is list, "invalid sdktool workload")
    modes = ("off","auto","adaptive")
    schedule = [(m,k) for seq in (modes,modes[::-1]) for m in seq for k in SDK]
    for row, (mode,k) in zip(data["records"],schedule,strict=True):
        v.need(type(row) is list and len(row) == 6 and row[:2] == [mode,k]
               and all(type(n) is int and 0 <= n < 2**63 for n in row[2:]) and row[2] > 0,
               "invalid sdktool record")
        n = 0 if mode == "off" else data["edges"][k]
        hits = n-data["changed"][k] if mode == "adaptive" and k != "cold" else 0
        v.need(row[3:] == [0,hits,n-hits], "invalid sdktool counts")
    return modes


def sdk():
    data = read("sdk")
    modes = check_sdk(data)
    print("sdktool", *modes, "wall seconds, paired speedup versus auto")
    for k in SDK:
        pairs = [[r[2] for r in data["records"] if r[:2] == [m,k]] for m in modes]
        speed = median(a/b for a,b in zip(pairs[1],pairs[2],strict=True))
        print(k, *[f"{median(values)/1e9:.3f}" for values in pairs], f"{speed:.3f}x")
    for mode in modes:
        times = [r[2] for r in data["records"] if r[0] == mode]
        print(mode, "total", f"{median((sum(times[:4]),sum(times[4:])))/1e9:.3f}")


def table(name, *args):
    data = read(name)
    check(data, *args)
    show(name, data, v.policies(data["format"]), ["cold", *data["edits"]])


if __name__ == "__main__":
    package()
    for sample in SAMPLES:
        table(*sample)
    sequence()
    sdk()
