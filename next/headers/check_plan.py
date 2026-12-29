#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the user-facing reporting command and both actual lab5 plans on 8,691 rows."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import coverage_qt as coverage
from coverage_qt import HERE, need, digest, old, assemble
import plan_tool

STORED=HERE/"results/preflight.json"


def test_tree(git):
    rows,_,_=coverage.inputs()
    labels=json.loads(old.RECORD.read_bytes())["categories"]
    with TemporaryDirectory() as name:
        root=Path(name).resolve()
        out=root/"layout"
        (out/"bin").mkdir(parents=True)
        (out/"lib").mkdir()
        assemble.render(out/"lib/igcc-lab")
        exe=out/"bin/igcc-lab-plan"
        exe.write_bytes(plan_tool.source())
        base,commands=coverage.stage(root,git,rows,labels)
        files=base/"compile_commands.json"
        original=digest(files)
        results={}
        for k in ("default","guards"):
            cmd=[sys.executable,"-IB",exe,base,"--json","--assume-igxx"]
            if k=="guards":
                cmd.append("--guards")
            p=subprocess.run(cmd,cwd=root,capture_output=True,timeout=180,check=True,
                             env={"LC_ALL":"C","IGCC_CACHE":"0","IGCC_PIPE":"0"})
            need(not p.stderr and all(word not in p.stdout for word in
                 (b".cpp",b"/",b".o",b"-O0",str(root).encode())),"unexpected text")
            results[k]=json.loads(p.stdout)
            need(digest(files)==original and list(base.iterdir())==[files],"database changed")
    return results


def verify(git=None,record=False):
    need(not record or (git and not STORED.exists()),"git and new report required")
    results=test_tree(git) if git else json.loads(STORED.read_text())["results"]
    doc=json.loads(coverage.RECORD.read_bytes())
    for mode in ("default","guards"):
        plan=doc["profiles"][mode]
        counts=Counter(plan["labels"])
        d=results[mode]
        need(d["format"]==2 and d["version"]==assemble.VERSION and d["keep"]=="none" and
             d["guards"] is (mode=="guards") and d["simulate"] and 0<d["changed"]<=8691
             and d["blocked"]==[] and d["minimum"]==3 and d["rows"]==8691,"command")
        need(d["groups"]==len(plan["groups"]) and d["guarded"]==counts["G"] and
             d["single_prefix"]==counts["S"] and d["candidates"]==8691-counts["."] and
             d["modes"]==dict(qml=counts["Q"],literal=counts["L"],nested=counts["G"]+counts["N"],
                               single=counts["X"]+counts["S"]) and
             d["shared"]==sum(counts[k] for k in "LQNG") and
             sum(d["skipped"].values())==counts["."]+counts["X"],"planner results")
        print(mode,d["groups"],"groups,",d["shared"],"files,",d["single_prefix"],"individuals")
    report=dict(format=1,inputs=digest(coverage.RECORD),test=digest(Path(__file__)),
                command=sha256(plan_tool.source()).hexdigest(),results=results)
    if record:
        with STORED.open("x") as out:
            json.dump(report,out,indent=2,sort_keys=True)
            out.write("\n")
    need(report==json.loads(STORED.read_bytes()),"different preflight")


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--git",type=Path)
    cli.add_argument("--record",action="store_true")
    opts=cli.parse_args()
    verify(opts.git,opts.record)
