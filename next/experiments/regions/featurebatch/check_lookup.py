#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline consistency check for a replay and the corresponding datestring report."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median

from measure_lookup import (METRICS, MODES, ROOT, SCOPE, canonical, digest, need, scripts,
                            validate_dates)


def validate(data,parent):
    raw = parent.read_bytes()
    prior = json.loads(gzip.decompress(raw))
    validate_dates(prior)
    need(set(data)=={"schema","scope","kind","scripts","parent","target","attempted","timed",
                     "decisions","evidence","rounds","counts","samples","summary","inspected"}
         and "/" not in json.dumps(data),"unexpected report fields")
    need(data["schema"]==1 and data["scope"]==SCOPE and data["kind"]==prior["context"]["kind"]
         and data["parent"]==digest(raw) and data["scripts"]==scripts(),"different report or code")

    expected = {}
    choices = Counter()
    for name,row in prior["rows"].items():
        choice = row["decision"]
        if all(not row[k]["status"] and row[k]["diagnostics"]==digest(b"")
               for k in ("initial","reference")):
            choices[choice] += 1
        if choice=="candidate":
            expected[name] = [choice,row["reference"]["output"],row["reference"]["deps"]]
        else:
            expected[name] = [choice,None,None]
    need(data["evidence"]==digest(canonical(expected)),"different decision or payload hash")
    need(data["target"]==prior["target"] and data["attempted"]==len(expected) and
         data["timed"]==sum(choices.values()) and data["decisions"]==dict(choices) and
         data["inspected"]==choices["candidate"]>0,"wrong denominator")

    counts = data["counts"]
    need(set(counts)==set(MODES),"counter modes")
    for c in counts.values():
        need(set(c)=={"stat","negative_stat","fstat","read","bytes"} and
             all(type(v) is int and v>=0 for v in c.values()) and
             0<c["read"]==c["fstat"]<=c["stat"]-c["negative_stat"] and c["bytes"]>0,
             "inspection counts")
    need(all(value<=counts["ordinary"][k] for k,value in counts["shared"].items()),
         "inconsistent sharing counts")

    rounds = data["rounds"]
    samples = data["samples"]
    need(type(rounds) is int and 2<=rounds<=40 and rounds%2==0 and len(samples)==rounds,
         "unbalanced rounds")
    for i,sample in enumerate(samples):
        need(set(sample)=={"ordinary","shared","order"} and
             sample["order"]==(["shared","ordinary"] if i%2 else ["ordinary","shared"]),
             "unbalanced pass order")
        for mode in MODES:
            row = sample[mode]
            need(set(row)==set(METRICS) and all(type(x) is int and x>0 for x in row.values())
                 and row["lookup_ns"]==row["inspect_ns"]+row["other_ns"],"measurement components")
    need(set(data["summary"])==set(METRICS),"summary fields")
    for metric in METRICS:
        pairs = [(s["ordinary"][metric],s["shared"][metric]) for s in samples]
        need(data["summary"][metric]==dict(ordinary=median(a for a,b in pairs),
             shared=median(b for a,b in pairs),paired_ratio=median(b/a for a,b in pairs),
             shared_lower=sum(b<a for a,b in pairs)),"wrong paired statistics")


if __name__=="__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("report",type=Path)
    p.add_argument("--parent",type=Path,default=ROOT/"featuredates/mac.json.gz")
    a = p.parse_args()
    data = json.loads(a.report.read_bytes())
    validate(data,a.parent)
    print(data["kind"],data["timed"],"timed",data["inspected"],"inspections")
    print(data["counts"])
    print(data["summary"])
