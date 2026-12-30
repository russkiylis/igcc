#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the unpacked lab6 CLI on Qt Creator, then change a dependency mid-session."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import assemble_lab as lab
import time_angle as run
import reload as recovery
from time_angle import CXX, ENGINE, LAUNCH, edits, idle, digest, need

BIN=Path("/usr/bin")
COMMAND=BIN/"igcc-lab"
PLAN=BIN/"igcc-lab-plan"
REPORT=BIN/"igcc-lab-report"


def buttons(root,extra):
    private=root/"edits"
    private.mkdir()
    original=edits.builder

    def use_installed(base,folder,mode,row,interactive_command):
        need(interactive_command==[COMMAND,"2",folder,"--overlap"],"changed reload fixture")
        command=[COMMAND,"edit",folder,"--overlap","--extra-parsers","2"]
        command.extend(extra)
        return original(base,folder,mode,row,interactive_command=command)

    with patch.object(edits,"builder",use_installed):
        return recovery.exercise(private,COMMAND)


def summary(root,report):
    path=root/"actual.json"
    with path.open("x") as f:
        json.dump(report,f)
    try:
        return json.loads(run.call(root,[REPORT,path,"--json"]))
    finally:
        path.unlink()


def verify_files():
    runtime={p.name:digest(p.read_bytes()) for p in ENGINE.iterdir() if p.is_file()}
    need({k:v for k,v in runtime.items() if k!="cc1plus"}==
         {k:digest(v) for k,v in lab.contents().items()},"runtime differs")
    for k,v in lab.tools().items():
        need((BIN/k).read_bytes()==v,"utility differs")
    need(COMMAND.read_bytes()==(lab.NEXT/"launch/igcc-lab").read_bytes(),"different CLI")
    return runtime


def exercise(root,options):
    run.qml.ENV.update(QT_HASH_SEED="0",LC_ALL="C.UTF-8")
    runtime=verify_files()
    source=root/"inputs"
    folder=root/"build"
    doc=dict(format=1,version=lab.VERSION,script=digest(Path(__file__).read_bytes()),
             runtime=runtime,launcher=digest(LAUNCH.read_bytes()),sources=run.src.extract(options.archive,source),
             runs=[],products=[])
    clean,changes=run.src.modifications(source)
    need(run.call(root,[COMMAND,"--version"]).strip()==("igcc-lab "+lab.VERSION).encode(),"different version")
    for mode in ("direct","normal","angles","combined"):
        for k,blob in clean.items():
            (source/"commands"/k).write_bytes(blob)
        live=mode!="direct"
        files,opts=run.configure(folder,source,options.private,CXX,True,live)
        need(doc.setdefault("options",opts)==opts,"different flags")
        row=dict(mode=mode,steps=[])
        arguments=["--angles"] if mode in ("angles","combined") else []
        if mode=="combined":
            arguments.append("--guards")
        if live:
            row["estimate"]=json.loads(run.call(root,[PLAN,folder,"--json",*arguments]))
        command=[COMMAND,"edit",folder,"--overlap",*arguments]
        if mode=="combined":
            command.extend(["--extra-parsers","2","--trim"])
        with edits.builder(root,folder,"checked" if live else "default",row,
                           interactive_command=command if live else None) as step:
            for i,(name,blob) in enumerate([("",b""),*changes]):
                if i:
                    (source/"commands"/name).write_bytes(blob)
                elapsed=step()
                product=run.snapshot(folder,files,i)
                if not doc["runs"]:
                    if i:
                        run.delta(doc["products"][i-1],product,name)
                    doc["products"].append(product)
                need(product==doc["products"][i],"packaged result differs from exp2")
                row["steps"].append(dict(products=edits.fingerprint(product),ns=elapsed))
        need(not idle()["count"],"resident process after EOF")
        if live:
            row["summary"]=summary(root,row["report"])
        doc["runs"].append(row)
        print(mode,[v["results"] for v in row.get("report",{}).get("steps",[])],flush=True)
        shutil.rmtree(folder)
    doc["changes"]=buttons(root,["--angles","--guards","--trim"])
    doc["summary"]=summary(root,doc["changes"]["report"])
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for item in ("archive","private","output"):
        p.add_argument(item,type=Path)
    opts=p.parse_args()
    need(not opts.output.exists(),"use a new output")
    with TemporaryDirectory() as tmp:
        d=exercise(Path(tmp).resolve(),opts)
    with opts.output.open("xb") as f:
        f.write(gzip.compress(json.dumps(d,sort_keys=True,separators=(",",":")).encode(),mtime=0))
