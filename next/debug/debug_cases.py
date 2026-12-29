#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay the unchanged language and QtConcurrent fixtures with the installed lab4 session."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from stage import NEXT, VERSION, need
sys.path[:0]=[str(NEXT/p) for p in ("editor","launch")]
import dialects_edit as language
from dialects_edit import CASES, DIALECTS, DEBUG, BATCH, lang, versions, fixture, require
import tasks
from mixed import edits, digest

MODES=("dialects","checked","balanced")


def sessions(data,mode):
    return data["sessions"] if mode=="dialects" else [
        r for r in data["runs"] if r["side"] in ("live","checked")]


def check_dialects(d):
    require(d["format"]==1 and d["script"]==digest(Path(language.__file__).read_bytes())
            and d["helpers"]==[digest(Path(m.__file__).read_bytes()) for m in (lang,edits)]
            and d["inputs"]==lang.inputs() and d["source"]==lang.SOURCE_SHA and d["debug"]==list(DEBUG)
            and d["edits"]==[digest(s.encode()) for s in versions().values()],"version or flags")
    with TemporaryDirectory() as name:
        require(fixture(Path(name)/"src")==d["fixture"],"fixture drift")
    require(set(d["products"])=={"7","8","9"} and
            all(set(v)==set(CASES) for v in d["products"].values()),"versions")
    for case,(_,value,strict) in CASES.items():
        rows=[d["products"][str(k)][case] for k in (7,8,9)]
        require(all(r["result"]==f"{value} {int(strict)} {k*6} igcc" for r,k in zip(rows,(7,8,9)))
                and all(len({r[x] for r in rows})==n for x,n in (("binary",3),("obj",3),("deps",1))),
                "stale object or dependencies")
    batches=[list(CASES)[i:i+BATCH] for i in range(0,len(CASES),BATCH)]
    require([t["cases"] for t in d["sessions"]]==batches,"batch list")
    for item in d["sessions"]:
        names=item["cases"]
        report=item["report"]
        require(report["interactive"] and report["mode"]=="edit" and report["version"]==VERSION
                and report["check"] and report["jobs"]==2 and len(report["steps"])==len(item["steps"])==2,
                "session")
        for i,step in enumerate(report["steps"]):
            products={n:d["products"][str(i+8)][n] for n in names}
            # All three files within each case share the same first header.
            # Only -g3 must keep three separate parser states.
            expected=Counter((v["obj"],"single" if DEBUG[list(CASES).index(n)%len(DEBUG)]=="-g3" else "literal")
                             for n,v in products.items() if n!="long-option")
            require(step["candidates"]==93 and step["groups"]==39 and report["minimum"]==3,
                    "unexpected grouping of C++ cases")
            count=sum(expected.values())
            require(item["steps"][i]["products"]==edits.fingerprint(products)
                    and 0<step["ns"]<=item["steps"][i]["ns"] and step["status"]==0
                    and step["served"]==step["verified"]==count and step["launched"]==len(names)
                    and step["reused"]==count*i and step["direct"]==len(names)-count,
                    ("dialect check",names,step["results"]))
            require(Counter((e["object"],e["mode"]) for e in step["events"])==expected and
                    all(e["result"]=="shared" and e["check_ns"]>0 and
                        (not e.get("overlap") or (i==1 and e["mode"]=="single"))
                        for e in step["events"]),"different objects or invalid route")
    print(len(DIALECTS),"standard spellings,",len(CASES),"programs, 62 checked edits, 2 forwarded")


def validate(data,mode):
    need(data["runner"]==digest(Path(__file__).read_bytes()) and data["test"]==mode,"compatibility runner")
    reports=[item["report"] for item in sessions(data,mode)]
    need(reports and all(t["version"]==VERSION and t["overlap"] is True and
                         t["check"] is (mode!="balanced") for t in reports),"wrong edit session")
    if mode=="dialects":
        check_dialects(data)
    else:
        need(data["mode"]==mode,"task mode")
        for trial in reports:
            for i,step in enumerate(trial["steps"]):
                need(sum(e.get("overlap",False) and e["result"]=="shared"
                         for e in step["events"])==int(i>0),"expected one stream per edit")


def exercise(root,args):
    need(subprocess.check_output(["igcc-lab","--version"],text=True).strip()=="igcc-lab "+VERSION,
         "wrong installation")
    original=edits.builder

    def builder(*a,interactive_command):
        # Only the additional CLI option differs from the lab3 workload.
        need(interactive_command[:2]==["igcc-lab","edit"],"unexpected entry point")
        return original(*a,interactive_command=[*interactive_command,"--overlap"])

    with patch.object(edits,"builder",builder), patch.object(tasks,"VERSION",VERSION):
        data=language.run(root) if args.mode=="dialects" else tasks.run(root,args)
    data.update(runner=digest(Path(__file__).read_bytes()),test=args.mode)
    return data


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("mode",choices=MODES)
    cli.add_argument("output",type=Path)
    cli.add_argument("--source",type=Path)
    cli.add_argument("--plain",type=Path)
    args=cli.parse_args()
    need(not args.output.exists() and (args.source or args.mode=="dialects") and
         (args.plain or args.mode!="balanced"),"bad input or existing output")
    with TemporaryDirectory() as tmp:
        report=exercise(Path(tmp).resolve(),args)
    with args.output.open("xb") as f:
        f.write(gzip.compress((json.dumps(report,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
    validate(report,args.mode)
