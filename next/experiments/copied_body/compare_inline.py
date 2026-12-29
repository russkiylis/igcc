#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the constexpr guard and its extension on actual compiler output and exit codes."""
from argparse import ArgumentParser
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from inline_body import (FLAGS,MODES,inputs,expanded,hashes,case,try_use,obs,SPLICE,require,
                         edits,run,digest,TOOL)
from case import Job,Snapshot
from try_use import execute,save


def plugin(root):
    d=root/"further"
    d.mkdir()
    shutil.copyfile(SPLICE/"pause.inc",d/"pause.inc")
    shutil.copyfile(obs.CORE/"build",d/"build")
    (d/"delta.cc").write_bytes(expanded())
    binary=d/"delta.so"
    out=run(["bash",d/"build",TOOL,binary],d)
    require(out.returncode==0 and binary.is_file(),out.stderr[:1650])
    return binary


def check(root,plugin,version,key,guard):
    root.mkdir()
    a,b=inputs(key)
    j=Job(root,root/"selection.cpp",root,["-std="+version,"-O0","-g0"],0)
    controls=[]
    for data,value in ((a,27),(b,13)):
        j.write(data)
        p=j.direct(TOOL).success()
        require(not p.diagnostics and execute(j,p)==value,"direct execution")
        controls.append(p)
    first,direct=controls
    require(first.obj!=direct.obj and first.deps==direct.deps,"direct object")
    c=Snapshot(root,j,plugin,a)
    d=dict(guard=guard,before=first.signatures(),after=direct.signatures(),values=[27,13])
    try:
        start,info=c.initial()
        start.check(first)
        d["locations"]=info["locations"]
        try:
            chosen=c.select(edits(a,b))
        except ValueError:
            d["decision"]="excluded"
            j.write(b)
            checked=j.direct(TOOL).success()
            checked.check(direct)
            d["result"]=execute(j,checked)
        else:
            require(len(chosen)==1,"single expression")
            out,stats=c.rebuild(b)
            d.update(output=out.signatures(),candidate=execute(j,out),changed=stats["changes"][0]["index"])
            if out.signatures()==direct.signatures():
                d.update(decision="matched",result=d["candidate"])
            else:
                d.update(decision="mismatch",result=execute(j,direct))
        require(d["result"]==13,"invalid fallback")
        c.parent.close()
    except BaseException:
        for file in ("facts","offsets","result","delta"):
            if (root/file).is_file():
                print(file,(root/file).read_text()[:450],flush=True)
        c.parent.close(force=True)
        raise
    return d


def compare(root,full):
    tools=(try_use.protected(root),plugin(root))
    doc=dict(format=1,full=full,compiler=obs.compiler(TOOL),inputs=hashes(),cases={},
             plugins=[digest(p.read_bytes()) for p in tools])
    for version in (FLAGS if full else ("c++20",)):
        tests={}
        for i,key in enumerate(MODES):
            rows=[]
            for j,binary in enumerate(tools):
                row=check(root/f"case-{version}-{i}-{j}",binary,version,key,bool(j))
                print(version,key,j,row["locations"],row["decision"],row.get("candidate"),row["result"],flush=True)
                rows.append(row)
            tests[key]=rows
        doc["cases"][version]=tests
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("out",type=Path)
    cli.add_argument("--full",action="store_true")
    opt=cli.parse_args()
    require(not opt.out.exists(),"new output required")
    with TemporaryDirectory() as temp:
        doc=compare(Path(temp).resolve(),opt.full)
    save(opt.out,doc)
