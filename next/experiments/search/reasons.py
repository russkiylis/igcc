#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Confirm the exact first rejection while opening unchanged Qt Creator sources, including Lua bindings."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"pass_cost"))
from observe import LIVE, compiler, digest, focus, jobs, prefixes, require
from driver import ENV, TIMEOUT

MARK = re.compile(rb"^igcc-input ((?:[0-9]+ ){6}[0-9]+)\n", re.M)
REJECT = b"igcc-resume: unsupported or changing include search\n"
TARGETS = ("main","messagemanager","settings")


def prepare(job, tool, trace):
    env = dict(ENV, IGCC_EXPERIMENT_CUT=str(job.cut))
    job.reset()
    with TemporaryFile() as err:
        proc = subprocess.run(job.command(tool,assembly=True), cwd=job.cwd, env=env,
                              input=b"wq",stdout=subprocess.PIPE,stderr=err,timeout=TIMEOUT)
        err.seek(0)
        stderr = err.read()
    notes = MARK.findall(stderr)
    require(not notes or (trace and len(notes)==1), "unexpected record")
    note = list(map(int,notes[0].split())) if notes else None
    if proc.returncode:
        require(proc.returncode in (1,125) and MARK.sub(b"",stderr)==REJECT and not proc.stdout,
                ("unrecognized refusal",proc.returncode,stderr[:260]))
        return dict(ready=False, reason=note)
    require(not stderr and re.fullmatch(rb"ready [0-9]+ [0-9]+ [0-9]+\ninputs (?:[0-9]+ ){3}[0-9]+\n",proc.stdout),
            ("unexpected success",stderr[:200]))
    return dict(ready=True, tokens=int(proc.stdout.split()[2]), inputs=list(map(int,proc.stdout.split()[5:])))


def trial(root, archive, tool):
    report = dict(format=1,script=digest(Path(__file__).read_bytes()),source=prefixes.ARCHIVE_SHA,
                  lab=compiler(LIVE),trace=compiler(tool),cases={})
    for key,job in jobs(root,archive,None,TARGETS):
        direct = prepare(job,LIVE,False)
        probed = prepare(job,tool,True)
        require(direct["ready"]==probed["ready"], "the observation changed the decision")
        if direct["ready"]:
            require(direct==probed,"different token count")
        report["cases"][key]=dict(input=digest(job.source.read_bytes()),cut=job.cut,base=direct,observed=probed)
        print(key,job.cut,probed,flush=True)
    return report


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("tool",type=Path)
    cli.add_argument("out",type=Path)
    a=cli.parse_args()
    require(not a.out.exists(),"existing report")
    with TemporaryDirectory() as tmp:
        result=trial(Path(tmp).resolve(),a.archive,a.tool.resolve())
    with a.out.open("xb") as f:
        f.write(gzip.compress((json.dumps(result,sort_keys=True)+"\n").encode(),mtime=0))
