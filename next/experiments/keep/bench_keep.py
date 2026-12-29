#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pay for one parser during a clean sdktool build and measure the first edit separately."""
from argparse import ArgumentParser,Namespace
from collections import Counter
from contextlib import contextmanager
import gzip
import json
from pathlib import Path
import re
from statistics import median
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
NEXT=HERE.parents[1]
# The same helper can select the private unpacked lab4 image on the test host.
if __name__=="__main__" and sys.argv[1:2]==["--child"]:
    sys.path.insert(0,str(HERE))
    import keep
    sys.exit(keep.run(Path(sys.argv[2]),sys.argv[3:]))

sys.path.insert(0,str(NEXT/"debug"))
import builds
from builds import MAIN,LIBRARY,edits,need,digest,totals
VERSION=builds.VERSION
ORDERS={
    "screen":(("live","kept"),),
    "checked":(("checked",),),
    "pairs":(("live","kept"),("kept","live"),("kept","live"),("live","kept")),
}


def scripts():
    return {k:digest((HERE/k).read_bytes()) for k in ("bench_keep.py","keep.py")}


def check(row,proj,profile):
    need(proj=="sdktool","wrong project")
    if row["side"]=="live":
        return ordinary(row,proj,profile)
    d=row["report"]
    checked=row["side"]=="checked"
    need(d["version"]==VERSION and d["jobs"]==2 and d["mode"]=="edit" and d["interactive"] and
         d["overlap"] and d["check"] is checked and len(d["steps"])==13,"session options")
    selected=None
    for i,s in enumerate(d["steps"]):
        main=i==0 or builds.b.fname(i)==MAIN
        served=1 if i else 18
        need(s["status"]==0 and s["served"]==served and s["launched"]==(1 if i else 25)
             and s["verified"]==served*checked and s["direct"]==s["launched"]-served and
             s["groups"]==7 and s["candidates"]==23,"session coverage")
        events=s["events"]
        need(Counter(e["result"] for e in events)==s["results"] and
             s["results"]==({"shared":1} if i else {"shared":18,"initial build":5}),"decisions")
        special=[e for e in events if e.get("kept_file")]
        need(len(special)==int(main),"selected input")
        for e in events:
            if e.get("kept_file"):
                need(e["mode"]=="single" and e["slot"]==2 and e["result"]=="shared"
                     and ("setup_ns" in e)==(not i),"retention")
                if selected is None:
                    selected=e["id"]
                need(selected==e["id"],"selected invocation changed")
            elif e["result"]=="shared":
                need(e["slot"] in (0,1) and e["mode"]=="nested","ordinary parent was displaced")
            need(bool(e.get("overlap"))==bool(i),"overlap changed")
        if i:
            need(s["reused"]==1,"unnecessary setup")


ordinary=builds.verify_report
builder=edits.builder


@contextmanager
def selected(root,folder,side,record,interactive_command=None):
    cmd=list(interactive_command)
    if side!="live":
        target=root/"ide/src/tools/sdktool"/MAIN
        engine=Path(cmd[2]).parent
        need(cmd[3]=="edit" and cmd[4]==folder and target.is_file(),"unexpected entry")
        cmd=["/usr/bin/python3","-IB",Path(__file__),"--child",engine,target,folder,"--overlap"]
    with builder(root,folder,side,record,interactive_command=cmd) as step:
        yield step


def summary(d):
    for side in ORDERS[d["mode"]][0]:
        rows=[r for r in d["runs"] if r["side"]==side]
        times=[(totals(r)[0],r["steps"][1]["ns"],*totals(r)[1:]) for r in rows]
        setup=[next(e for e in r["report"]["steps"][int(side=="live")]["events"]
                    if e["mode"]=="single" and e["result"]=="shared") for r in rows]
        print(side,"clean/first/all edits/session",*(f"{median(v)/1e9:.4f}" for v in zip(*times,strict=True)),
              "setup ms",round(median(e["setup_ns"] for e in setup)/1e6,1),
              "resident MiB",round(median(e["rss_kib"] for e in setup)/1024,1))


def bench(args):
    opt=Namespace(project="sdktool",profile="debug",mode=args.mode,sources=args.archive.resolve(strict=True),
                  image=args.image.resolve(strict=True),plain=None,previous=None)
    saved=builds.ORDERS
    # Keep the project, edits, clean build and program tests identical to lab4.
    try:
        builds.ORDERS=ORDERS
        builds.verify_report=check
        edits.builder=selected
        with TemporaryDirectory() as folder:
            doc=builds.bench(Path(folder).resolve(),opt)
    finally:
        builds.ORDERS=saved
        builds.verify_report=ordinary
        edits.builder=builder
    doc["retention"]=scripts()
    summary(doc)
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for key in ("archive","image","report"):
        cli.add_argument(key,type=Path)
    cli.add_argument("--mode",choices=ORDERS,required=True)
    opts=cli.parse_args()
    need(not opts.report.exists(),"existing output")
    raw=(json.dumps(bench(opts),sort_keys=True,separators=(",",":"))+"\n").encode()
    need(not re.search(rb"/(work|tmp|Users|home|Volumes)/|ssh-ed25519|192\.168\.",raw),"private report")
    with opts.report.open("xb") as f:
        f.write(gzip.compress(raw,mtime=0))
