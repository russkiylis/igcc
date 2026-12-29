#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Deliberately test an unguarded prototype and insist on rejecting its stale output."""
from argparse import ArgumentParser
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from case import (TOOL,SPLICE,Job,Snapshot,CASES,FLAGS,obs,inputs,safe,sources,run,
                  require,edits,digest)
from trial import save


def protected(root):
    dest=root/"checked"
    dest.mkdir()
    shutil.copyfile(SPLICE/"pause.inc",dest/"pause.inc")
    shutil.copyfile(obs.CORE/"build",dest/"build")
    (dest/"delta.cc").write_bytes(safe())
    binary=dest/"delta.so"
    p=run(["bash",dest/"build",TOOL,binary],dest)
    require(not p.returncode and binary.is_file(),p.stderr[:1400])
    return binary


def execute(job,product):
    # Only execute these tiny controlled programs from this source file.
    obj=job.out/"snapshot.o"
    exe=job.out/"selection"
    obj.write_bytes(product.obj)
    p=run([TOOL,obj,"-o",exe],job.out)
    require(not p.returncode and not p.stderr and not p.stdout,p.stderr[:340])
    r=run([exe],job.out)
    require(not r.stderr and not r.stdout and r.returncode in (13,27),"unexpected result")
    return r.returncode


def exercise(root,plugin,name,version,guard):
    root.mkdir()
    a,b=sources(name)
    j=Job(root,root/"selection.cpp",root,["-std="+version,"-O0","-g0"],0)
    cause=edits(a,b)
    j.write(a)
    plain=j.direct(TOOL).success()
    j.write(b)
    after=j.direct(TOOL).success()
    require(not plain.diagnostics and not after.diagnostics and plain.obj!=after.obj and
            plain.deps==after.deps,"direct builds")
    c=Snapshot(root,j,plugin,a)
    item=dict(guard=guard,before=plain.signatures(),after=after.signatures(),
              values=[execute(j,p) for p in (plain,after)])
    require(item["values"]==[27,13],"control program")
    try:
        first,info=c.initial()
        first.check(plain)
        item["locations"]=info["locations"]
        if guard and name!="ordinary":
            try:
                c.select(cause)
            except ValueError:
                item["refused"]=True
            else:
                raise ValueError("constant-evaluation body should be excluded")
            j.write(b)
            clean=j.direct(TOOL).success()
            clean.check(after)
            item["accepted"]=execute(j,clean)
        else:
            rebuilt,stats=c.rebuild(b)
            require(len(stats["changes"])==1 and rebuilt.deps==after.deps and not rebuilt.diagnostics,
                    "unexpected result")
            item.update(refused=False,output=rebuilt.signatures(),candidate=execute(j,rebuilt),
                        changed=stats["changes"][0]["index"])
            if name=="ordinary":
                rebuilt.check(after)
                item["accepted"]=item["candidate"]
            else:
                require(not guard and rebuilt.obj!=after.obj and item["candidate"]==27,"expected stale caller")
                # An independent ordinary compilation is the only accepted answer.
                item["accepted"]=execute(j,after)
        require(item["accepted"]==13,"incorrect result")
        c.parent.close()
    except BaseException:
        for file in ("facts","offsets","result","delta"):
            if (root/file).is_file():
                print(file,(root/file).read_text()[:370],flush=True)
        c.parent.close(force=True)
        raise
    return item


def trial(root,full):
    plugins=(obs.plugin(root,"splice.cc"),protected(root))
    doc=dict(format=1,full=full,compiler=obs.compiler(TOOL),inputs=inputs(),
             plugins=[digest(p.read_bytes()) for p in plugins],cases={})
    for version in (FLAGS if full else ("c++20",)):
        doc["cases"][version]={}
        for case in CASES:
            rows=[]
            for i,plugin in enumerate(plugins):
                label="-".join([version,case,str(i)])
                row=exercise(root/label,plugin,case,version,bool(i))
                rows.append(row)
                print(label,row["locations"],row.get("candidate","refused"),row["accepted"],flush=True)
            doc["cases"][version][case]=rows
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("report",type=Path)
    p.add_argument("--full",action="store_true")
    opt=p.parse_args()
    require(not opt.report.exists(),"new report")
    with TemporaryDirectory() as tmp:
        data=trial(Path(tmp).resolve(),opt.full)
    save(opt.report,data)
