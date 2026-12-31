#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""An isolated CMake + Ninja test for a real Qt header edit and a warm disk cache."""
from argparse import ArgumentParser
from contextlib import chdir, nullcontext
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

import ninja_graph as g
from ninja_graph import canonical, digest, j, m, need, read
import parallel as p
from dispatch import Dispatch, endpoint
from verify_graph import validate


def setup(a):
    base,sources,ctx = j.configure(a)
    need(ctx["kind"]=="object" and not ctx["skipped"] and len(set(sources))==47,
         "expected 47 native sources")
    p.sources_checked(ctx)
    test = g.Plan(base,sources,a.launcher)
    keys = {s.name:m.slots.action(test,s) for s in sources}
    need(len(set(keys.values()))==47,"command collision")
    return test,sources,dict(ctx,actions=keys,commands=test.binding(sources),
                             launcher=digest(read(a.launcher)[0]),probe=digest(read(g.PROBE)[0]))


def build(a,stage,context,record,where):
    before = read(g.NINJA_LOG)[0] if g.NINJA_LOG.exists() else b""
    expected = m.AFTER if stage in ("gcc","batch") else m.slots.BEFORE
    warm = stage=="batch"
    seed = stage=="seed"
    begin = now()
    test,sources,ctx = setup(a)
    need(ctx==context, "different configuration")
    p.private_file(test.header,expected)
    hits,lookup = {},0
    server = None
    if warm:
        cache,state = p.open_seed(record)
        hits,stats = p.collect_choices(cache,test,sources,state)
        lookup = stats["lookup_ns"]
        server = Dispatch(test,j.Slots(Path("rebuilt"),create=True),cache=cache,hits=hits)
    elif seed:
        server = Dispatch(test,j.Slots(p.ROOT,create=True))
    else:
        # Ordinary GCC pays no experimental preflight. The launcher execs
        # the driver immediately when IGCC_LAB_SESSION is absent.
        begin = now()
    with (endpoint(server) if server else nullcontext(test.tool.env)) as env:
        ready = now()
        g.ninja(test,a.jobs,env)
        end = now()
    after = g.check_edges(test,before)
    g.check_noop(test,a.jobs,after)
    need(setup(a)[2]==context,"configuration changed during build")
    p.private_file(test.header,expected)
    products = g.verify_files(test,sources,where,save=stage in ("seed","gcc"))
    if seed:
        j.census(server.rules)
        need(set(server.pins)==set(ctx["actions"].values()),"incomplete seed")
        record.update(format=1,context=ctx,lookup=server.pins,rules=server.rules,
                      products=products["products"])
    if warm:
        p.open_seed(record)
        need(all(products["products"][src.name]==record["products"][src.name] for src in hits),
             "different restored bytes")
    row = dict(stage=stage,setup_ns=ready-begin,ninja_ns=end-ready,total_ns=end-begin,
               lookup_ns=lookup,edges=len(sources),hits=len(hits),compiled=len(sources)-len(hits),
               noop=True,**products)
    print(stage,round(row["total_ns"]/1e9,4),"s",len(hits),"hits, deps and no-op OK",flush=True)
    return row


def study(a):
    base,sources,_ = j.configure(a)
    old = p.private_file(base.header,m.slots.BEFORE)
    new = m.slots.switch(old)
    # This external object is the same consumer as in featureparallel. Build
    # it once against the edited configuration, outside the timed graph.
    source = Path.cwd()/"probe.cpp"
    with source.open("xb") as stream:
        stream.write(j.linked.MAIN)
    with p.replaced(base.header,old,new):
        j.linked.command(base.tool.env,[base.tool.ref,*base.flags,"-c",source,"-o",g.PROBE])
    g.configure(base,sources,a.launcher,a.work/"fixture")
    test,sources,ctx = setup(a)
    print("Ninja ready",len(test.outputs),"edges, jobs",a.jobs,flush=True)
    record = {}
    with TemporaryDirectory(dir=a.work) as first,TemporaryDirectory(dir=a.work) as second:
        steps = [build(a,"seed",ctx,record,Path(first))]
        with p.replaced(base.header,old,new):
            steps.append(build(a,"gcc",ctx,record,Path(second)))
        # Let Ninja perform the reverse edit with ordinary GCC. This both
        # recreates the pre-edit graph and verifies every traced output.
        steps.append(build(a,"rewind",ctx,record,Path(first)))
        j.Slots(p.ROOT).commit(record)
        record = dict(record,seal=digest(canonical(record)))
        with p.replaced(base.header,old,new):
            steps.append(build(a,"batch",ctx,record,Path(second)))
    p.private_file(base.header,m.slots.BEFORE)
    return dict(format=1,jobs=a.jobs,commands=ctx["commands"],launcher=ctx["launcher"],steps=steps)


class CLI(ArgumentParser):
    def error(self,message):
        self.exit(2,"Invalid graph arguments\n")


def failure(exc):
    # The runner can run in a private tree. Keep raw subprocess errors,
    # argv, file paths and diagnostics out of the status stream.
    locations = []
    tb = exc.__traceback__
    while tb:
        file = Path(tb.tb_frame.f_code.co_filename).name
        if file in {"run_graph.py","ninja_graph.py","dispatch.py","verify_graph.py",
                    "jobs.py","parallel.py","linked_dates.py","slots.py"}:
            locations.append(f"{file[:-3]}@{tb.tb_lineno}")
        tb = tb.tb_next
    return "Ninja refused " + type(exc).__name__ + " " + " ".join(locations)


def main():
    cli = CLI(description=__doc__)
    cli.add_argument("--autogen",type=Path,required=True)
    cli.add_argument("--launcher",type=Path,required=True)
    cli.add_argument("--jobs",type=int,default=2)
    a = j.native.options(cli)
    a.launcher = a.launcher.resolve(strict=True)
    a.autogen = a.autogen.resolve(strict=True)
    a.mkspec = None
    need(a.private and not a.sysroot and a.launcher.is_file() and os.access(a.launcher,os.X_OK)
         and 1<=a.jobs<=min(12,len(os.sched_getaffinity(0))),"wrong platform, launcher, or job limit")
    g.safe(a.work)
    os.umask(0o077)
    j.native.prepare(a)
    with chdir(a.work):
        result = study(a)
        summary = validate(result)
        p.store(Path("ninja.json"),result)
        print(summary,flush=True)


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        print(failure(exc),file=sys.stderr,flush=True)
        sys.exit(1)
