#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise one unknown edit through a real, frozen Qt CMake target. Aggregate stdout only."""
from collections import Counter
from contextlib import chdir, nullcontext
import json
import os
import re
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

import holdout as h
from holdout import canonical, digest, j, need, read
sys.path.insert(0,str(h.HERE.parent/"featureninja"))
import dispatch
import ninja_graph as g
import parallel as p
import run_graph
from verify_holdout import measurement, validate

ROOT = Path("neutral")


class Rejected(ValueError):
    pass


def reason(exc):
    if isinstance(exc,subprocess.TimeoutExpired):
        return "timeout"
    if isinstance(exc,FileNotFoundError) and str(exc.filename).endswith(".d"):
        return "missing-depfile"
    if isinstance(exc,Rejected) and exc.args and exc.args[0] in (
            "compile-error","link-error","ninja-error","unexpected-diagnostic",
            "missing-depfile","stale-depfile","different-output","different-graph","code-drift"):
        return exc.args[0]
    if exc.args and isinstance(exc.args[0],tuple) and exc.args[0][:1]==("compiler failed",):
        return "compile-error"
    return "validation-failed"


def invoke(env,jobs):
    # Quiet suppresses progress. Compiler diagnostics must not be silently
    # accepted or printed into a status stream from a private checkout.
    result = subprocess.run(["ninja","--quiet","-j",str(jobs),"-d","keepdepfile","app"],
                            stdin=subprocess.DEVNULL,capture_output=True,timeout=900,env=env)
    if result.returncode:
        if re.search(rb"(?m)^FAILED:.*[.]cpp[.]o(?:\s|$)",result.stdout):
            raise Rejected("compile-error")
        if re.search(rb"(?m)^FAILED:.*\bapp(?:\s|$)",result.stdout):
            raise Rejected("link-error")
        raise Rejected("ninja-error")
    if result.stdout or result.stderr:
        raise Rejected("unexpected-diagnostic")


def dependency_state(test,before=None):
    stamps = {}
    for obj in test.outputs.values():
        path = g.depfile(obj)
        try:
            st = path.lstat()
        except FileNotFoundError:
            if before is not None:
                raise Rejected("missing-depfile") from None
            continue
        if not path.is_file() or path.is_symlink() or st.st_size<=0:
            raise Rejected("missing-depfile")
        stamp = st.st_dev,st.st_ino,st.st_size,st.st_ctime_ns,st.st_mtime_ns
        if before is not None and before.get(path)==stamp:
            raise Rejected("stale-depfile")
        stamps[path] = stamp
    return stamps


class Requests(dispatch.Dispatch):
    """Delegate misses before touching either requested output."""
    def __init__(self,test,cache,choices):
        self.decisions = choices
        hits = {s:payload for s,(_,payload) in choices.items() if payload is not None}
        super().__init__(test,None,cache=cache,hits=hits)

    def serve(self,key):
        src = self.test.keys.get(key)
        need(src in self.decisions,"unknown request")
        if src in self.hits:
            return super().serve(key)
        with self.lock:
            need(src not in self.seen,"duplicate request")
            self.seen.add(src)
            self.rules[src.name] = self.decisions[src][0]
        return False


def configure(a):
    base,sources,ctx = j.configure(a)
    need(ctx["kind"]=="object" and not ctx["skipped"] and sources,"incomplete fixture")
    plan = g.Plan(base,sources,a.launcher)
    # The pinned fixture also builds its older, feature-specific action map.
    # Neither the neutral index nor the experiment identity uses those keys.
    del ctx["actions"]
    commands = {s.name:[plan.command(s,False),plan.command(s,True),plan.env(s,True)] for s in sources}
    identity = digest(canonical([ctx,commands,plan.tool.env,digest(read(a.launcher)[0]),
                                  digest(read(g.PROBE)[0])]))
    return plan,sources,identity


def outputs(test,sources,folder,save):
    """Take the control from actual results. No expected changed objects or consumer text."""
    def check(path):
        raw = read(path,512<<20)[0]
        copy = folder/path.name
        if save:
            with copy.open("xb") as stream:
                stream.write(raw)
        else:
            if read(copy,512<<20)[0]!=raw:
                raise Rejected("different-output")
        return digest(raw)
    products = {}
    for src in sources:
        obj = test.outputs[src]
        products[src.name] = [check(obj),check(g.depfile(obj))]
    members = "".join(test.outputs[s].name+"\n" for s in sources).encode()
    j.linked.command(test.tool.env,["/usr/bin/ar","t",g.ARCHIVE],members)
    run = subprocess.run([g.APP.absolute()],env=test.tool.env,stdin=subprocess.DEVNULL,
                         capture_output=True,timeout=30)
    need(not run.returncode and not run.stderr,"consumer failed")
    deps,links = g.graph(test)
    return dict(products=products,archive=check(g.ARCHIVE),app=check(g.APP),consumer=digest(run.stdout),
                members=digest(members),deps=deps,link_deps=links)


def measure(a,stage,identity,expected,folder,reference=None,*,store=None,seal=None):
    before = read(g.NINJA_LOG)[0] if g.NINJA_LOG.exists() else b""
    start = now()
    test,sources,actual = configure(a)
    need(identity==actual,"configuration changed")
    p.private_file(test.header,digest(expected))
    stamps = dependency_state(test)
    decisions = {}
    controller = None
    lookup_ns = 0
    if stage=="seed":
        controller = dispatch.Dispatch(test,store)
    elif stage=="batch":
        lookup_start = now()
        cache = h.Store(ROOT)
        decisions = h.lookup(cache,test,sources,seal,frozen=a.frozen)
        lookup_ns = now()-lookup_start
        controller = Requests(test,cache,decisions)
    else:
        need(stage in ("control","rewind","gcc"),"unknown stage")
        start = now()
    with (dispatch.endpoint(controller) if controller else nullcontext(test.tool.env)) as env:
        ready = now()
        invoke(env,a.jobs)
        end = now()
    dependency_state(test,stamps)
    log = g.check_edges(test,before)
    g.check_noop(test,a.jobs,log)
    need(configure(a)[2]==identity,"input drift")
    p.private_file(test.header,digest(expected))
    result = outputs(test,sources,folder,reference is None)
    if reference is not None:
        if reference!=result:
            raise Rejected("different-graph")
    hits = sum(payload is not None for _,payload in decisions.values())
    rules = dict(Counter(reason for reason,_ in decisions.values()))
    stats = dict(stage=stage,total_ns=end-start,setup_ns=ready-start,ninja_ns=end-ready,
                 lookup_ns=lookup_ns,edges=len(sources),hits=hits,compiled=len(sources)-hits,
                 rules=rules,noop=True,outputs=digest(canonical(result)),link_deps=result["link_deps"])
    print(stage,round(stats["total_ns"]/1e9,4),"s",hits,"hits",stats["compiled"],"compiled",flush=True)
    return stats,result


def study(a):
    version = measurement()
    base,sources,ctx = j.configure(a)
    old = read(base.header)[0]
    # Absolute paths differ across disposable roots. Keep the original
    # command keys for lookup, normalize only this comparison fingerprint.
    flags = [f.replace(str(a.work),"<work>") for f in base.flags]
    fixture = digest(canonical([ctx["sources"],ctx["images"],ctx["mkspec"],digest(old),flags,
                                digest(read(a.launcher)[0]),digest(j.linked.MAIN)]))
    print("measurement",version[:16],"fixture",fixture[:16],flush=True)
    src = Path.cwd()/"probe.cpp"
    with src.open("xb") as stream:
        stream.write(j.linked.MAIN)
    j.linked.command(base.tool.env,[base.tool.ref,*base.flags,"-c",src,"-o",g.PROBE])
    g.configure(base,sources,a.launcher,a.work/"fixture")
    test,sources,identity = configure(a)
    with TemporaryDirectory(dir=a.work) as first,TemporaryDirectory(dir=a.work) as second:
        original,edited = Path(first),Path(second)
        store = h.Store(ROOT,create=True)
        seed,initial = measure(a,"seed",identity,old,original,store=store)
        # Keep the bytes identical and update mtime. Let Ninja really rebuild.
        with p.replaced(test.header,old,old):
            control,ordinary = measure(a,"control",identity,old,original,initial)
        seal = store.seal(test,sources,ordinary["products"])
        del store
        # No selected key, replacement bytes or post-edit products exist in
        # the sealed index. The candidate infers a possible edit at lookup.
        if a.feature:
            changed = h.flip(old,a.feature)
        elif a.replacement:
            changed = read(a.replacement)[0]
        else:
            changed = old
        order = ("batch","gcc") if a.reverse else ("gcc","batch")
        with p.replaced(test.header,old,changed):
            left,result = measure(a,order[0],identity,changed,edited,seal=seal)
        rewind,_ = measure(a,"rewind",identity,old,original,initial)
        with p.replaced(test.header,old,changed):
            right,_ = measure(a,order[1],identity,changed,edited,result,seal=seal)
        p.private_file(test.header,digest(old))
        need(digest(canonical(h.Store(ROOT).load()))==seal,"modified pre-edit state")
        if measurement()!=version:
            raise Rejected("code-drift")
        return dict(format=1,jobs=a.jobs,measurement=version,fixture=fixture,
                    steps=[seed,control,left,rewind,right])


def main():
    cli = run_graph.CLI(description=__doc__)
    cli.add_argument("--autogen",type=Path,required=True)
    cli.add_argument("--launcher",type=Path,required=True)
    cli.add_argument("--jobs",type=int,default=2)
    cli.add_argument("--reverse",action="store_true")
    pick = cli.add_mutually_exclusive_group(required=True)
    pick.add_argument("--feature")
    pick.add_argument("--replacement",type=Path)
    pick.add_argument("--touch",action="store_true")
    a = j.native.options(cli)
    a.launcher = a.launcher.resolve(strict=True)
    a.autogen = a.autogen.resolve(strict=True)
    if a.replacement:
        a.replacement = a.replacement.resolve(strict=True)
    a.mkspec = None
    need(a.private and not a.sysroot and os.access(a.launcher,os.X_OK)
         and 1<=a.jobs<=min(12,len(os.sched_getaffinity(0))),"bad setup")
    os.umask(0o077)
    g.safe(a.work)
    j.native.prepare(a)
    with chdir(a.work):
        data = study(a)
        summary = validate(data)
        p.store(Path("holdout.json"),data)
        print(json.dumps(summary,sort_keys=True),flush=True)


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        tb = exc.__traceback__
        codes = []
        while tb:
            module = Path(tb.tb_frame.f_code.co_filename).stem
            if module in ("holdout","run_holdout"):
                codes.append(f"{module}@{tb.tb_lineno}")
            tb = tb.tb_next
        print(reason(exc)," ".join(codes),run_graph.failure(exc),file=sys.stderr)
        sys.exit(1)
