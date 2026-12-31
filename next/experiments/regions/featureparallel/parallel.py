#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure two linked Qt edits with bounded parallelism. Private frozen trees only."""
from argparse import ArgumentParser
from contextlib import chdir, contextmanager
import fcntl
import multiprocessing
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

from jobs import (OBJ, Slots, body_pair, build, canonical, census, compare_directories, digest,
                  linked, m, manifest, member, native, need, original, read, scripts, setup, wide)

SIDES = ("gcc","batch")
SCENARIOS = ("header","body")
READY = Path("seed.json")
ROOT = Path("slots")
PROBE = Path("probe.o")


def store(path,record):
    with path.open("xb") as f:
        f.write(canonical(record)+b"\n")


def load(path):
    raw = read(path)[0]
    data = original.decode(raw)
    need(raw==canonical(data)+b"\n", "noncanonical report")
    return data


def sources_checked(ctx):
    original.check_sources({n:k for n,k in ctx["sources"].items() if n!=wide.MOC})


def edited(ctx,scenario):
    need(scenario in SCENARIOS,"unknown scenario")
    if scenario=="header":
        return ctx
    name = body_pair.BODY
    need(ctx["sources"][name]==original.EDIT["before"], "unexpected original C++")
    return dict(ctx,sources={**ctx["sources"],name:original.EDIT["after"]})


def private_file(path,expected):
    raw,stat = read(path)
    need(stat.st_nlink==1 and path.resolve()==path and digest(raw)==expected, "wrong private input")
    return raw


def seed(a):
    native.prepare(a)
    with chdir(a.work):
        test,sources,ctx = setup(a)
        sources_checked(ctx)
        jobs = max(a.jobs)
        with TemporaryDirectory(dir=a.work) as name:
            first = Path(name)/"seed"
            start = now()
            cache = Slots(ROOT,create=True)
            traced,pins,rules = build(test,sources,jobs,new=cache,seed=True)
            compiled = now()
            census(rules)
            need(set(pins)==set(ctx["actions"].values()), "incomplete generation")
            old_ids = manifest(sources)
            OBJ.rename(first)
            begin = now()
            fresh,_,_ = build(test,sources,jobs)
            control = now()-begin
            need(manifest(sources)==old_ids, "trace changed initial outputs")
            compare_directories(first,OBJ)
            OBJ.rename(Path(name)/"ordinary")
        private_file(test.header,m.slots.BEFORE)
        need(setup(a)[2]==ctx, "seed inputs changed")
        start_commit = now()
        cache.commit(dict(format=1,context=ctx,lookup=pins,rules=rules,products=old_ids))
        elapsed = compiled-start+now()-start_commit
        files = [p for p in ROOT.rglob("*") if p.is_file()]
        doc = dict(format=1,jobs=jobs,seed_ns=elapsed,control_ns=control,
                   trace=traced,gcc=fresh,bytes=sum(p.stat().st_size for p in files),
                   seal=digest(canonical(cache.load())),context=ctx,products=old_ids,rules=rules)
        store(READY,doc)
        print("seed",jobs,elapsed,control,doc["bytes"],flush=True)


def open_seed(record):
    cache = Slots(ROOT)
    state = cache.load()
    need(digest(canonical(state))==record["seal"] and state["context"]==record["context"] and
         state["products"]==record["products"] and state["rules"]==record["rules"] and
         set(state["lookup"])==set(state["context"]["actions"].values()),
         "wrong slot generation")
    census(state["rules"])
    return cache,state


def collect_choices(cache,test,sources,state):
    result,stats = m.replay(cache,test,sources,state["lookup"],"shared",frozen=True)
    hits = {}
    for src,(reason,payload) in zip(sources,result,strict=True):
        need(reason==state["rules"][src.name] and (reason=="candidate")==bool(payload),
             "late or unproved decision")
        if payload:
            hits[src] = payload
    need(len(hits)==41,"incorrect hit count")
    return hits,stats


def check_difference(before,after,names):
    need(before.keys()==after.keys(), "changed source set")
    need(all(before[k][1]==after[k][1] for k in before), "dependency change")
    need({k for k in before if before[k][0]!=after[k][0]}==set(names), "object changes")


def measure(a,case,jobs,side,dest,record,probe):
    # The Python process is fresh on each side. No parsed input or loaded
    # slot survives from a previous invocation. The ordinary driver command
    # is preconfigured, the cached side pays the extra preparation cost.
    with chdir(a.work):
        expected = edited(record["context"],case)
        if side=="gcc":
            test,sources,ctx = setup(a)
            need(ctx==expected, "changed baseline inputs")
        members = [*sorted(k for k in expected["sources"] if k!=wide.MOC),wide.MOC]
        ordered = "".join(member(Path(k)).name+"\n" for k in members).encode()
        need(digest(ordered)==original.MEMBERS,"unexpected archive members")
        begin = now()
        options = {}
        lookup = {}
        if side=="batch":
            test,sources,ctx = setup(a)
            need(ctx==expected, "changed batch inputs")
            private_file(test.header,m.AFTER)
            cache,state = open_seed(record)
            hits,lookup = collect_choices(cache,test,sources,state)
            options = dict(old=cache,new=Slots(dest/"new",create=True),hits=hits)
        else:
            need(side=="gcc","unknown control")
        checked = now()
        group,_,published = build(test,sources,jobs,**options)
        compiled = now()
        paths = [member(s) for s in sources]
        middle,end,archive,app = linked.link(test,dest,PROBE,paths)

        # These checks, output moves and program execution stay outside the timer.
        need([s.name for s in sources]==members and setup(a)[2]==ctx and
             digest(read(PROBE)[0])==probe, "inputs changed during compilation")
        private_file(test.header,m.AFTER)
        ids = manifest(sources)
        check_difference(record["products"],ids,linked.CHANGED)
        if side=="batch":
            need(set(published)=={s.name for s in sources if s not in hits}, "missing publication")
            need(all(ids[s.name]==record["products"][s.name] for s in hits), "wrong restored bytes")
        linked.command(test.tool.env,["/usr/bin/ar","t",archive],ordered)
        count = 1 if case=="header" else 7
        linked.command(test.tool.env,[app],f"event and state {count}\n".encode())
        row = dict(setup_lookup_ns=checked-begin,compile_restore_ns=compiled-checked,
                   archive_ns=middle-compiled,link_ns=end-middle,total_ns=end-begin,
                   hits=41 if side=="batch" else 0,products=digest(canonical(ids)),
                   members=digest(ordered),archive=digest(read(archive,512<<20)[0]),
                   app=digest(read(app,512<<20)[0]))
        OBJ.rename(dest/"products")
        store(dest/"timing.json",dict(row=row,group=group,lookup=lookup,ids=ids,count=count))
        print(case,jobs,side,row["total_ns"],"peak",group["peak"],flush=True)


def run_child(target,*args):
    proc = multiprocessing.get_context("spawn").Process(target=target,args=args)
    proc.start()
    proc.join()
    need(proc.exitcode==0, ("worker failed",target.__name__,proc.exitcode))


def same_files(root):
    left,right = [root/side for side in SIDES]
    compare_directories(left/"products",right/"products")
    for name in ("libcommands.a","app"):
        need(read(left/name,512<<20)[0]==read(right/name,512<<20)[0],"different "+name)


def schedule(jobs,pairs):
    for index in range(pairs):
        for jobs_count in jobs[::(-1 if index%2 else 1)]:
            yield jobs_count,index,list(SIDES[::(-1 if index%2 else 1)])


def run_case(a,case,record,probe):
    groups = []
    for jobs,index,order in schedule(a.jobs,a.pairs):
        results = {}
        with TemporaryDirectory(dir=a.work) as temp:
            folder = Path(temp)
            for side in order:
                path = folder/side
                path.mkdir(mode=0o700)
                run_child(measure,a,case,jobs,side,path,record,probe)
                results[side] = load(path/"timing.json")
            same_files(folder)
            ratio = linked.validate({s:r["row"] for s,r in results.items()})
            print(case,jobs,"pair",index,round(ratio,5),flush=True)
            groups.append(dict(jobs=jobs,index=index,order=order,results=results))
    return groups


@contextmanager
def replaced(path,original_data,successor):
    need(private_file(path,digest(original_data))==original_data, "wrong original")
    path.write_bytes(successor)
    try:
        yield
    finally:
        need(private_file(path,digest(successor))==successor, "unexpected concurrent editor")
        path.write_bytes(original_data)


def study(a):
    with chdir(a.work):
        base,sources,ctx = setup(a)
        record = load(READY)
        sources_checked(ctx)
        need(ctx==record["context"], "wrong original context")
        open_seed(record)
        header = private_file(base.header,m.slots.BEFORE)
        path, = (s for s in sources if s.name==body_pair.BODY)
        need(path==a.source/"commands"/body_pair.BODY, "expected private InputEventCommand")
        original_cpp = private_file(path,original.EDIT["before"])
        updated = body_pair.mutate(original_cpp)
        need(digest(updated)==original.EDIT["after"], "unexpected C++ successor")
        with replaced(base.header,header,m.slots.switch(header)):
            with TemporaryDirectory(dir=a.work) as temp:
                src = Path(temp)/"probe.cpp"
                src.write_bytes(linked.MAIN)
                need(not PROBE.exists() and not PROBE.is_symlink(),"unexpected previous probe")
                linked.command(base.tool.env,[base.tool.ref,*base.flags,"-c",src,"-o",PROBE])
            try:
                probe = digest(read(PROBE)[0])
                header_rows = run_case(a,"header",record,probe)
                with replaced(path,original_cpp,updated):
                    body_rows = run_case(a,"body",record,probe)
            finally:
                PROBE.unlink()
        need(setup(a)[2]==ctx and record==load(READY),"input drift")
        open_seed(record)
        return dict(format=1,jobs=a.jobs,pairs=a.pairs,seed=record,consumer=probe,
                    main=digest(linked.MAIN),scripts=scripts(),affinity=len(os.sched_getaffinity(0)),
                    cases=dict(header=header_rows,body=body_rows))


def main():
    from verify_parallel import validate
    p = ArgumentParser(description=__doc__)
    p.add_argument("--autogen",type=Path,required=True)
    p.add_argument("--jobs",nargs="+",type=int,default=[2])
    p.add_argument("--pairs",type=int,choices=(1,2,4),default=2)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--seed-only",action="store_true")
    mode.add_argument("--resume",action="store_true")
    a = native.options(p)
    a.autogen = a.autogen.resolve(strict=True)
    a.mkspec = None
    os.umask(0o077)
    need(a.sysroot is None and a.private and len(set(a.jobs))==len(a.jobs) and
         all(1<=n<=min(12,len(os.sched_getaffinity(0))) for n in a.jobs), "unavailable job count")
    root = a.work
    output = root/("parallel-"+"-".join(map(str,a.jobs))+f"-p{a.pairs}.json")
    need(not output.exists() and not output.is_symlink(), "choose a fresh results path")
    clone = root/"project"
    if not a.resume:
        need(not root.exists() and not root.is_symlink() and
             not any(p.is_symlink() for p in a.source.rglob("*")), "fresh workspace and plain sources")
        root.mkdir(mode=0o700)
        shutil.copytree(a.source,clone,symlinks=True)
        clone.chmod(0o700)
    m.slots.private(root)
    m.slots.private(clone)
    need(all(not p.is_symlink() for p in clone.rglob("*")), "private plain source copy required")
    need(all(read(s)[0]==read(clone/s.relative_to(a.source))[0] for s in wide.inventory(a.source)),
         "different project")
    a.source,a.work = clone,root/"build"
    with (root/"lock").open("a+b") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not a.resume:
            run_child(seed,a)
        if a.seed_only:
            return
        m.slots.private(a.work)
        report = study(a)
        result = validate(report)
        store(output,report)
        print(result,flush=True)


if __name__=="__main__":
    main()
