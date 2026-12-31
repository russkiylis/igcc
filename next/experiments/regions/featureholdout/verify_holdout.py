#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check a paired run without a known feature, hit count or expected changed output."""
from argparse import ArgumentParser
import json
from pathlib import Path

import holdout as h
from holdout import canonical, digest, need, read

HEADER = {"format","jobs","measurement","fixture","steps"}
COUNTS = {"edges","hits","compiled","link_deps"}
CLOCKS = {"total_ns","setup_ns","ninja_ns","lookup_ns"}
FIELDS = COUNTS|CLOCKS|{"rules","noop","stage","outputs"}
HIT = {"unchanged","feature"}
REASONS = HIT|{"unsupported-edit","unsupported-input","unavailable","unrecorded","changed-input",
               "visit-count","observed","definition-history","unfrozen"}


def measurement():
    here = h.HERE
    src = here.parents[2]
    paths = [here/name for name in ("holdout.py","run_holdout.py","verify_holdout.py")]
    paths += [here.parent/"featureninja"/name for name in
              ("dispatch.py","ninja_graph.py","run_graph.py","verify_graph.py")]
    paths += [src/"launch/routes.py",src/"launch/environment.inc",src/"lab/plan.py",
              here.parent/"features/gate.py",here.parent/"features/measure.py"]
    return digest(canonical([h.j.scripts(),{str(p.relative_to(src)):digest(read(p)[0]) for p in paths}]))


def fingerprint(value):
    return type(value) is str and h.m.slots.HEX.fullmatch(value) and value!=digest(b"")


def step(row,edges):
    need(type(row) is dict and set(row)==FIELDS and row["noop"] is True and
         fingerprint(row["outputs"]),"incomplete step")
    need(all(type(row[k]) is int and 0<=row[k]<2**63 for k in CLOCKS|COUNTS)
         and row["ninja_ns"]>0 and row["lookup_ns"]<=row["setup_ns"]
         and row["setup_ns"]+row["ninja_ns"]==row["total_ns"],"bad timing")
    need(row["link_deps"] in (0,1) and row["edges"]==edges>0 and
         row["compiled"]+row["hits"]==edges,"edge counts")
    rules = row["rules"]
    need(type(rules) is dict and set(rules)<=REASONS
         and all(type(v) is int and 0<v<=edges for v in rules.values()),"rule counts")
    if row["stage"]=="batch":
        need(row["lookup_ns"]>0 and sum(rules.values())==edges and
             sum(rules.get(k,0) for k in HIT)==row["hits"] and len(HIT&rules.keys())<=1,
             "bad cache accounting")
    else:
        need(not rules and not row["hits"] and not row["lookup_ns"],"control used cache")


def validate(data):
    need(type(data) is dict and set(data)==HEADER and type(data["format"]) is int and
         data["format"]==1 and type(data["jobs"]) is int and 1<=data["jobs"]<=12 and
         data["measurement"]==measurement() and fingerprint(data["fixture"]),"different experiment")
    rows = data["steps"]
    need(type(rows) is list and len(rows)==5,"incomplete pair")
    order = [r["stage"] for r in rows]
    need(order in (["seed","control","gcc","rewind","batch"],
                   ["seed","control","batch","rewind","gcc"]),"unexpected sequence")
    for row in rows:
        step(row,rows[0]["edges"])
    results = {r["stage"]:r for r in rows}
    for group in (("seed","control","rewind"),("gcc","batch")):
        need(len({(results[k]["outputs"],results[k]["link_deps"]) for k in group})==1,
             "mismatched controls")
    gcc,batch = results["gcc"],results["batch"]
    return dict(jobs=data["jobs"],first=order[2],hits=batch["hits"],compiled=batch["compiled"],
                gcc_ns=gcc["total_ns"],batch_ns=batch["total_ns"],lookup_ns=batch["lookup_ns"],
                speedup=round(gcc["total_ns"]/batch["total_ns"],5),
                changed=gcc["outputs"]!=results["control"]["outputs"])


def check(path):
    raw = read(path,512<<10)[0]
    data = json.loads(raw)
    need(canonical(data)+b"\n"==raw,"noncanonical report")
    return data,validate(data)


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("report",type=Path,nargs="+")
    args = cli.parse_args()
    try:
        runs = [check(path) for path in args.report]
        need(len({data["fixture"] for data,_ in runs})==1,"different fixture")
        for _,summary in runs:
            print(json.dumps(summary,sort_keys=True))
    except Exception:
        cli.exit(2,"Holdout report refused\n")
