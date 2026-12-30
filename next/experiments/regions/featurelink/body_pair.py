#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Apply two edits in a new disposable fixture. Never change the supplied sources or slots."""
from argparse import ArgumentParser
from contextlib import chdir
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import linked_dates as bench
from linked_dates import (AFTER, MAIN, Slots, canonical, command, configure, digest, m,
                          native, need, read)

BODY="inputeventcommand.cpp"


def mutate(data):
    old = b"    if (m_type == QEvent::Leave)\n        return;"
    new = b"    if (m_type == QEvent::Leave) {\n        m_count = 7;\n        return;\n    }"
    need(data.count(old)==1 and new not in data,"unexpected input event implementation")
    return data.replace(old,new)


def study(a):
    with chdir(a.work):
        raw = read(Path("report.json.gz"))[0]
        prior = json.loads(gzip.decompress(raw))
        m.validate_dates(prior,a.source)
        before,sources,context = configure(a)
        need(context==prior["context"] and context["kind"]=="object" and
             digest(read(before.header)[0])==AFTER,"different generation")
        old = Slots(Path("slots")).load()
        bench.validate_parent(prior,old)
        root = a.work.parent
        src = root/"probe.cpp"
        main = root/"probe.o"
        src.write_bytes(MAIN)
        command(before.tool.env,[before.tool.ref,*before.flags,"-c",src,"-o",main])
        # Before changing C++, prove the exact same consumer observed count 1.
        with bench.scratch(root), TemporaryDirectory(dir=root) as temp:
            reference=bench.execute(a,before,sources,"batch",Path(temp),main,prior)
        path, = (p for p in sources if p.name==BODY)
        need(path.resolve()==root/"project"/"commands"/BODY and path.stat().st_nlink==1
             and prior["rows"][BODY]["decision"]!="candidate","private cold input required")
        data = read(path)[0]
        successor = mutate(data)
        edit = dict(name=BODY,before=digest(data),after=digest(successor))
        need(context["sources"][BODY]==edit["before"],"changed seed")
        path.write_bytes(successor)
        tool,same,after = configure(a)
        need(sources==same and after==dict(context,sources={**context["sources"],BODY:edit["after"]}),
             "additional input change")
        result = bench.pairs(a,tool,sources,root,main,prior,edit)
        need(all(reference[k]!=result["runs"][0]["gcc"][k] for k in ("products","archive","app")),
             "changed behaviour must reach final link")
        need(read(Path("report.json.gz"))[0]==raw and configure(a)[2]==after and
             Slots(Path("slots")).load()==old and digest(read(tool.header)[0])==AFTER,
             "different inputs at end")
        return dict(format=1,edit=edit,parent=digest(raw),scripts=m.scripts(),main=digest(MAIN),
                    benchmark=digest(Path(bench.__file__).read_bytes()),measurement=digest(Path(__file__).read_bytes()),
                    previous=reference,counts=[1,7],**result)


def run(a):
    need(not a.out.exists() and not a.out.is_symlink() and a.out.parent.is_dir() and
         not a.out.resolve().is_relative_to(a.source),"unused external result required")
    with TemporaryDirectory(dir=a.out.parent) as name:
        root=Path(name).resolve()
        original = a.source
        a.source=root/"project"
        a.work=root/"work"
        need(not any(p.is_symlink() for p in original.rglob("*")),"plain private copy required")
        shutil.copytree(original,a.source,symlinks=True)
        script=Path(m.slots.HERE)/"run.py"
        # The producer and first header transition exit before the combined trial.
        subprocess.run([sys.executable,"-B","-Werror",script,a.control,a.trace,a.source,a.work,
                        "--private",a.private,"--autogen",a.autogen,"--frozen"],check=True,
                       stdin=subprocess.DEVNULL,timeout=1500)
        result=study(a)
        # Preserve the full provenance beside the local result for a later audit.
        parent=read(a.work/"report.json.gz")[0]
        need(digest(parent)==result["parent"],"changed private parent")
        with a.out.with_suffix(".parent.json.gz").open("xb") as saved:
            saved.write(parent)
        return result


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    for key in ("control","trace","source"):
        cli.add_argument(key,type=Path)
    for key in ("private","autogen","out"):
        cli.add_argument("--"+key,type=Path,required=True)
    cli.add_argument("--frozen", action="store_true",required=True)
    cli.add_argument("--pairs",type=int,choices=(2,4),default=2)
    cli.add_argument("--reverse",action="store_true")
    a=cli.parse_args()
    a.sysroot=a.mkspec=None
    for key in ("control","trace","source","private","autogen"):
        setattr(a,key,getattr(a,key).resolve(strict=True))
    os.umask(0o077)
    result=run(a)
    with a.out.open("xb") as f:
        f.write(canonical(result)+b"\n")
    print("verified same consumer, count 1 -> 7",flush=True)
