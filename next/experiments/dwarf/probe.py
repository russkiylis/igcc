#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""A quick cost and byte check on real .cpp / .h pairs, all work in an owned temporary directory."""
from argparse import ArgumentParser
from dataclasses import replace
from pathlib import Path
import gzip
import json
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"focus"))
from debug_modes import SingleFile, sections, digest, compiler, need
from driver import ENV
sys.path.insert(0,str(HERE.parent/"nested"))
from trial import group, prefixes, unpack

REF=Path("/usr/lib/igcc/toolchains/16/bin/g++")
OPTIONS={
    "normal":("-g",), "v4":("-g","-gdwarf-4"), "terse":("-g1",),
    "gdb":("-ggdb",), "verbose":("-g3",),"v5":("-gdwarf-5",),
    "none":("-g0",),"only4":("-gdwarf-4",), "two":("-g2",)
}


def compare(a,b):
    result=dict(candidate=a.signatures(),reference=b.signatures())
    if a.obj and b.obj:
        aa,bb=sections(a.obj),sections(b.obj)
        result["changed"]=sorted(k for k in set(aa)|set(bb) if aa.get(k)!=bb.get(k))
        result["debug"]=sorted(k for k in aa if k.startswith(".debug"))
    return result


def collect(root,engine,folder,cap,mode):
    entries,meta=group(root,folder,cap)
    jobs=[replace(j,flags=[*j.flags,*OPTIONS[mode]]) for j in entries]
    out=dict(group=folder,mode=mode,inputs=meta,records=[])
    results=[]
    start=monotonic_ns()
    with SingleFile(jobs[0],engine/"nested") as parent:
        out["setup_ns"]=parent.setup_ns
        for job in jobs:
            results.append(parent.sibling(job.source))
    out["batch_ns"]=monotonic_ns()-start
    # Store only section identities, never the bytes, local file paths or messages.
    start=monotonic_ns()
    controls=[job.direct(REF).success() for job in jobs]
    out["control_ns"]=monotonic_ns()-start
    print(folder,mode,cap,"shared",round(out["batch_ns"]/1e9,3),"direct",round(out["control_ns"]/1e9,3),flush=True)
    for trial,reference,job in zip(results,controls,jobs):
        details=compare(trial,reference)
        details.update(wall=trial.elapsed,reference_ns=reference.elapsed,source=job.source.name)
        if trial.status:
            details.update(refused=b"igcc-resume: unsupported assembly or file state" in trial.diagnostics)
        if trial.signatures()!=reference.signatures():
            delta=[k for k,v in trial.signatures().items() if reference.signatures()[k]!=v]
            print(job.source.name,trial.status,details.get("refused"),delta,details.get("changed",[])[:10],flush=True)
        out["records"].append(details)
    print(sum(r["candidate"]==r["reference"] for r in out["records"]),"match",flush=True)
    return out


def study(root,o):
    unpack(root,o.archive)
    doc=dict(format=1,compiler=compiler(o.engine/"nested"),reference=compiler(REF),
             archive=prefixes.ARCHIVE_SHA,scripts={k:digest((HERE/k).read_bytes()) for k in
              ("build","inject.py","dwarf.mk","probe.py","../focus/focus.py","../focus/debug_modes.py",
               "../nested/trial.py","../watch/branch.py","../resume/driver.py")},runs=[])
    for name in o.modes:
        doc["runs"].append(collect(root,o.engine,o.folder,o.count,name))
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for k in ("archive","engine","out"):
        cli.add_argument(k,type=Path)
    cli.add_argument("--modes",nargs="+",choices=OPTIONS,default=["normal"])
    cli.add_argument("--folder",choices=("sdk","utils","cpp"),default="sdk")
    cli.add_argument("--count",type=int,default=3)
    o=cli.parse_args()
    o.engine=o.engine.resolve(strict=True)
    need(1<o.count<=79 and not o.out.exists(),"output exists or invalid size")
    with TemporaryDirectory() as t:
        data=study(Path(t).resolve(),o)
    with o.out.open("xb") as out:
        out.write(gzip.compress((json.dumps(data,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
