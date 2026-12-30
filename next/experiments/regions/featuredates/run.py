#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Record one generation, exit, reload, edit datestring and compare every output."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import chdir
import gzip
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic_ns as clock

from slots import AFTER, BEFORE, HERE, Slots, action, canonical, digest, native, need, read, switch, wide

STAGES = ("lookup_ns","restore_ns","rebuild_ns","publish_ns")


def pins():
    base = HERE.parent
    files = {"dates":HERE/"run.py", "slots":HERE/"slots.py", "wide":Path(wide.__file__),
             "native":Path(native.__file__), "direct":base/"direct.py", "store":base/"store.py",
             "trial":base/"trial.py", "log":base/"featuretrace/check.py"}
    return {key:digest(read(path)[0]) for key,path in files.items()}


def configure(a):
    test = native.Test(a)
    platform = wide.platform(test,a)
    files = wide.inventory(a.source)
    generated = wide.generated(a)
    skipped = {}
    if generated:
        files.append(generated)
    else:
        skipped[wide.MOC] = "no-compatible-autogen"
    active = []
    for src in files:
        if src.is_file() and not src.is_symlink():
            active.append(src)
        else:
            skipped[src.name] = "missing-source"
    need(len(active)+len(skipped)==wide.COUNT and active, "target size")
    context = dict(images=test.tool.identities, kind=test.manifest["kind"], mkspec=platform,
                   sources={s.name:digest(read(s)[0]) for s in active}, skipped=skipped,
                   actions={s.name:action(test,s) for s in active}, scripts=pins())
    return test,active,context


def reference(test,src):
    test.clear()
    start = clock()
    status = wide.compile_one(test,src,False)
    elapsed = clock()-start
    return elapsed, wide.collect(test,status)


def seed(a):
    native.prepare(a)
    with chdir(a.work):
        test,sources,context = configure(a)
        cache = Slots(Path("slots"),create=True)
        rows,lookup = {},{}
        for src in sources:
            test.clear()
            start = clock()
            status = wide.compile_one(test,src,True)
            compiled = clock()
            actual = wide.collect(test,status)
            pin, proof = cache.publish(test,src,actual,True)
            lookup[action(test,src)] = pin
            end = clock()
            _, control = reference(test,src)
            need(actual==control,(src.name,"initial compiler disagreement"))
            rows[src.name] = dict(compile_ns=compiled-start, fill_ns=end-compiled, **proof,
                                  initial=wide.identity(actual), initial_control=wide.identity(control))
            print("seed",src.name,proof["rule"],proof["sequence"],flush=True)
        cache.commit(dict(format=1,context=context,lookup=lookup,rows=rows))


def query(test,src,cache,index):
    test.clear()
    start = clock()
    decision, payload = cache.lookup(test,src,index)
    found = clock()
    if decision=="candidate":
        cache.restore(test,payload)
        end = clock()
        rebuilt, published, restored = 0,0,end-found
        status = (0,b"")
    else:
        status = wide.compile_one(test,src,True)
        compiled = clock()
        result = wide.collect(test,status)
        cache.publish(test,src,result,False)
        end = clock()
        rebuilt, published, restored = compiled-found,end-compiled,0
    raw = wide.collect(test,status)
    return raw,dict(decision=decision,lookup_ns=found-start,restore_ns=restored,
                    rebuild_ns=rebuilt,publish_ns=published,total_ns=end-start)


def summary(rows):
    clean = {n:r for n,r in rows.items() if r["initial"]["status"] == r["final"]["status"] == 0 and
             r["initial"]["diagnostics"] == r["final"]["diagnostics"] == digest(b"")}
    changed = lambda key:sorted(n for n,r in clean.items() if r["initial"][key]!=r["final"][key])
    totals = {key:sum(r[key] for r in clean.values()) for key in
              (*STAGES,"total_ns","control_ns","compile_ns","fill_ns")}
    return dict(attempted=len(rows),clean=len(clean),
                rejected_or_failed=sorted(set(rows)-set(clean)),
                decisions=dict(Counter(r["decision"] for r in clean.values())),
                changed_products=changed("output"), changed_deps=changed("deps"),
                read=sum("u" in r["sequence"] for r in clean.values()),
                repeated=sum(r["sequence"].count("d")>1 for r in clean.values()), times=totals)


def edit(a):
    with chdir(a.work):
        begin = clock()
        test,sources,context = configure(a)
        ready = clock()
        cache = Slots(Path("slots"))
        previous = cache.load()
        need(context==previous["context"],"different inputs, location or tools")
        loaded = clock()
        changed = switch(read(test.header)[0])
        need(test.header.resolve()==test.header and test.header.stat().st_nlink==1, "private copy")
        test.header.write_bytes(changed)
        rows = previous["rows"]
        for i,src in enumerate(sources):
            if i%2==0:
                control_ns,control = reference(test,src)
            actual, timing = query(test,src,cache,previous["lookup"])
            if i%2:
                control_ns,control = reference(test,src)
            need(actual==control,(src.name,"edited status, diagnostics, product or dependency mismatch"))
            row = rows[src.name]
            row.update(timing, control_ns=control_ns, first=i%2==0, final=wide.identity(actual),
                       reference=wide.identity(control))
            need(row["decision"]==row["rule"],(src.name,"unexpected late rejection"))
            if row["decision"]=="candidate":
                need(row["sequence"]=="d" and row["visits"]==1 and row["initial"]==row["final"],
                     "unsafe hit")
            print("edit",src.name,row["decision"],
                  row["initial"]["output"]!=row["final"]["output"],
                  row["initial"]["deps"]!=row["final"]["deps"],flush=True)
        need(digest(read(test.header)[0])==AFTER, "changed configuration")
        tally = summary(rows)
        blobs = [p for p in cache.blobs.glob("*/*") if p.is_file()]
        result = dict(format=1,target=wide.COUNT, switch="datestring", header=[BEFORE,AFTER],
                      context=context, rows=rows, summary=tally, setup_ns=ready-begin,
                      reload_ns=loaded-ready, with_setup_ns=loaded-begin+tally["times"]["total_ns"],
                      blobs=len(blobs), blob_bytes=sum(p.stat().st_size for p in blobs))
        with Path("report.json.gz").open("xb") as f:
            f.write(gzip.compress(canonical(result)+b"\n",mtime=0))
        print(tally, flush=True)


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("--mkspec",type=Path)
    p.add_argument("--autogen",type=Path)
    p.add_argument("--phase",choices=("seed","edit"))
    a=native.options(p)
    for key in ("mkspec","autogen"):
        if getattr(a,key):
            setattr(a,key,getattr(a,key).resolve(strict=True))
    os.umask(0o077)
    if a.phase=="seed":
        seed(a)
    elif a.phase=="edit":
        edit(a)
    else:
        for step in ("seed","edit"):
            subprocess.run([sys.executable,"-B",str(Path(__file__).resolve()),*sys.argv[1:],
                            "--phase",step],check=True)


if __name__=="__main__":
    main()
