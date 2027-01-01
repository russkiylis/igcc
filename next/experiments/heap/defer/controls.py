#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Negative controls for optional collection deferral. No machine settings are changed."""
from argparse import ArgumentParser
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from compare import f, p, report_gc, require, unpack, validate_build

SCENARIOS = ("hidden", "limited", "visible")


def check(doc, scenario):
    constraints = {"ordinary": scenario == "visible"}
    if scenario == "visible":
        constraints.update(expand=False, checking=False, bounded=False)
    require(set(doc) == {"scenario", "gc_ms", "plugin"} and doc["scenario"] == scenario
            and set(doc["gc_ms"]) == set(constraints), "controls")
    for k, absent in constraints.items():
        value = doc["gc_ms"][k]
        require(type(value) is int and 0 <= value <= 240000 and value % 10 == 0
                and (value == 0) == absent, "unexpected collection timing in " + k)
    if scenario == "visible":
        counters = doc["plugin"]
        require(type(counters) is list and len(counters) == 2 and counters[0] == counters[1]
                and all(type(n) is int and n > 0 for n in counters), "plugin callbacks")
    else:
        require(doc["plugin"] == [], "unexpected plugin")
    return doc


def run(a, root):
    import resource
    engines = {m:validate_build(a.work,getattr(a,m),m)[0] for m in ("base","trial")}
    require(all(p.defaults(e) == {"expand":100,"heapsize":262144} for e in engines.values()),
            "initial GGC parameters changed")
    unpack(root,a.archive)
    jobs,_ = f.group(root,"lua")
    job, = (j for j in jobs if j.source.stem == "gui")
    job = replace(job,out=root)
    products = job.direct(p.TOOL).success().signatures()
    trial = engines["trial"]
    gc = {"ordinary":report_gc(job,trial,products)}
    callbacks = []
    if a.scenario == "visible":
        gc["expand"] = report_gc(job,trial,products,["--param=ggc-min-expand=100"])
        gc["checking"] = report_gc(job,trial,products,["-fchecking=1"])
        old = resource.getrlimit(resource.RLIMIT_AS)
        require(old[0] == resource.RLIM_INFINITY, "expected an unlimited process")
        try:
            # The harness and its child alone inherit this soft limit.
            resource.setrlimit(resource.RLIMIT_AS, (8 << 30,old[1]))
            require(p.defaults(trial) == {"expand":100,"heapsize":262144}, "limit changed defaults")
            gc["bounded"] = report_gc(job,trial,products)
        finally:
            resource.setrlimit(resource.RLIMIT_AS,old)
        plugin = p.build(root)
        for engine in engines.values():
            result = p.measure(job,engine,"base",plugin)
            require(result["product"] == products, "plugin output changed")
            callbacks.append(result["collections"])
    return check(dict(scenario=a.scenario,gc_ms=gc,plugin=callbacks),a.scenario)


def main():
    cli = ArgumentParser(description=__doc__)
    for key in ("work","archive","base","trial","out"):
        cli.add_argument(key,type=Path)
    cli.add_argument("scenario",choices=SCENARIOS)
    a = cli.parse_args()
    require(not a.out.exists() and not a.out.is_symlink(), "output exists")
    with TemporaryDirectory(dir=a.out.parent) as path:
        doc = run(a,Path(path).resolve())
    with a.out.open("x") as f:
        json.dump(doc,f,sort_keys=True)
        f.write("\n")
    print(doc)


if __name__ == "__main__":
    main()
