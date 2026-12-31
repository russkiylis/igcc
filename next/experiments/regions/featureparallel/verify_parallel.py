#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check a complete private parallel experiment. Print timings and counters only."""
from argparse import ArgumentParser
from pathlib import Path
from statistics import median

from jobs import (body_pair, canonical, census, digest, linked, need, original, peak, scripts,
                  wide)
from parallel import SIDES, SCENARIOS, check_difference, load, schedule, sources_checked


def positive(value):
    return type(value) is int and value>0


def check_jobs(group,names,limit,elapsed):
    intervals = group["intervals"]
    need(set(intervals)==set(names) and all(type(v) is list and len(v)==2 and
         all(type(t) is int for t in v) and 0<=v[0]<v[1]<=elapsed for v in intervals.values()),
         "incomplete or inconsistent process intervals")
    measure = peak(intervals.values())
    need(type(group["peak"]) is int and min(2,len(names),limit)<=measure==group["peak"]<=limit,
         "incorrect parallelism")


def products(ids,names):
    need(set(ids)==set(names) and all(type(pair) is list and len(pair)==2 and
         all(map(original.checksum,pair)) for pair in ids.values()), "invalid object / depfile set")


def check_seed(record,affinity):
    ctx = record["context"]
    need(record["format"]==1 and ctx["kind"]=="object" and not ctx["skipped"] and
         ctx["scripts"]==scripts() and original.checksum(record["seal"]), "wrong seed")
    sources_checked(ctx)
    names = set(ctx["sources"])
    need(wide.MOC in names and len(names)==47 and original.checksum(ctx["sources"][wide.MOC]),
         "unexpected generated input")
    for key in ("actions","trace_env"):
        values = ctx[key]
        need(set(values)==names and len(set(values.values()))==len(names) and
             all(map(original.checksum,values.values())), "invalid command map")
    images = ctx["images"]
    need(set(images)=={"base","trace","base_cc1plus","trace_cc1plus","assembler"} and
         all(map(original.checksum,images.values())) and images["base"]!=images["trace"]
         and images["base_cc1plus"]!=images["trace_cc1plus"],"compiler identities")
    need(all(positive(record[k]) for k in ("jobs","seed_ns","control_ns","bytes")) and
         record["jobs"]<=min(affinity,12), "wrong seed timings or workers")
    check_jobs(record["trace"],names,record["jobs"],record["seed_ns"])
    check_jobs(record["gcc"],names,record["jobs"],record["control_ns"])
    products(record["products"],names)
    rules = record["rules"]
    need(set(rules)==names,"missing decisions")
    census(rules)
    return names,{k for k,v in rules.items() if v!="candidate"}


def check_sample(data,case,side,limit,names,misses,seed):
    row,stats = data["row"],data["lookup"]
    ids = data["ids"]
    products(ids,names)
    need(data["count"]==(7 if case=="body" else 1) and type(data["count"]) is int,
         "wrong consumer result")
    original.check_row(row,side,False)
    need(digest(canonical(ids))==row["products"],"wrong output fingerprints")
    check_difference(seed["products"],ids,linked.CHANGED)
    if side=="batch":
        need(set(stats)=={"lookup_ns","inspect_ns","other_ns"} and
             all(map(positive,stats.values())) and stats["inspect_ns"]+stats["other_ns"]==
             stats["lookup_ns"]<=row["setup_lookup_ns"], "bad lookup time")
    else:
        need(not stats,"control bypass")
    check_jobs(data["group"],misses if side=="batch" else names,limit,row["compile_restore_ns"])
    return row


def validate(report):
    affinity,workers,pairs = report["affinity"],report["jobs"],report["pairs"]
    need(report["format"]==1 and report["main"]==digest(linked.MAIN) and
         original.checksum(report["consumer"]) and report["scripts"]==scripts(),
         "unexpected inputs")
    need(positive(affinity) and workers and len(set(workers))==len(workers) and
         all(positive(n) and n<=min(12,affinity) for n in workers) and
         positive(pairs) and pairs in (1,2,4), "unexpected schedule")
    seed = report["seed"]
    names,misses = check_seed(seed,affinity)
    need(set(report["cases"])==set(SCENARIOS), "missing scenario")
    control = {}
    summary = {}
    for case in SCENARIOS:
        rows = report["cases"][case]
        need(len(rows)==len(workers)*pairs, "wrong number of pairs")
        samples = {n:[] for n in workers}
        for group,(jobs,index,order) in zip(rows,schedule(workers,pairs),strict=True):
            results = group["results"]
            need(type(group["jobs"]) is int and type(group["index"]) is int and
                 (group["jobs"],group["index"],group["order"])==(jobs,index,order) and
                 set(results)==set(SIDES),"wrong order")
            measured = {s:check_sample(results[s],case,s,jobs,names,misses,seed) for s in SIDES}
            ratio = linked.validate(measured)
            status = (results["gcc"]["ids"],measured["gcc"]["archive"],measured["gcc"]["app"])
            need(control.setdefault(case,status)==status,"drift across rounds or parallelism levels")
            samples[jobs].append((measured["gcc"]["total_ns"],measured["batch"]["total_ns"],
                                  ratio,results["gcc"]["group"]["peak"],
                                  results["batch"]["group"]["peak"]))
        summary[case] = {}
        for n,values in samples.items():
            gcc,batch,ratios,g_peak,b_peak = zip(*values,strict=True)
            summary[case][n] = dict(gcc_ns=median(gcc),batch_ns=median(batch),
                                   paired_speedup=round(median(ratios),5),
                                   faster=sum(r>1 for r in ratios),gcc_peaks=list(g_peak),
                                   batch_peaks=list(b_peak))
    check_difference(control["header"][0],control["body"][0],{body_pair.BODY})
    need(all(a!=b for a,b in zip(control["header"][1:],control["body"][1:],strict=True)),
         "source change did not reach final link")
    return summary


if __name__=="__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("report",type=Path)
    args = p.parse_args()
    print(validate(load(args.report)))
