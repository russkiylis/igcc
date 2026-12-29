#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Syntax-only regression probes. Keep the original failure and classify each command separately."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256, file_digest
import json
from pathlib import Path
import re
import shutil
from subprocess import PIPE,run
from tempfile import TemporaryDirectory

from cases import HERE, CASES, DIALECTS

def digest(data):
    return sha256(data).hexdigest()

def file_sha(p):
    with p.open("rb") as fp:
        return file_digest(fp,"sha256").hexdigest()

def stamp():
    return {k:file_sha(HERE/k) for k in ("cases.py","probe.py","nested.C")}

def commands(kind, trial):
    if kind=="arm":
        return dict(homebrew=["g++-16"],apple=["clang++"])
    driver="/usr/lib/igcc/toolchains/16/bin/g++"
    if kind=="linux":
        return dict(gnu=[driver,"-B/work/kit/build/study050b/plain16/"],
                    native=[driver,"-B/work/native/optimized/gcc/"],
                    exp2=[driver],lab5=[driver,"-B/work/headers1/bolt/"],
                    debian=["g++-14"],clang=["clang++-19"])
    if trial is None:
        raise ValueError("missing compiler folder")
    return dict(trial=[driver,"-B"+str(trial.resolve())+"/"])

def identity(cmd,clang):
    def output(flag):
        return run([*cmd,flag],check=True,stdout=PIPE,stderr=PIPE,timeout=10).stdout.decode().strip()
    path=Path(shutil.which(cmd[0])) if clang else Path(output("-print-prog-name=cc1plus"))
    if len(cmd)>1 and path.resolve()!=(Path(cmd[1][2:])/"cc1plus").resolve():
        raise ValueError("unexpected compiler")
    return dict(target=output("-dumpmachine"),version=output("--version").splitlines()[0],
                image=file_sha(path))

def classify(rc,err):
    if b"internal compiler error" in err and b"iterative_hash_template_arg" in err:
        return "ice_hash"
    if rc not in (0,1) or re.search(
            rb'internal compiler error|please submit a (full )?bug report|stack dump|segmentation fault|'
            rb'unrecognized command-line option|invalid value|unknown argument|fatal error:|'
            rb'No such file or directory|Killed signal',err,re.I):
        return "tool_error"
    if rc==0 and b"error:" not in err:
        return "accept"
    if rc==1 and b"error:" in err:
        if re.search(rb"static assertion failed",err):
            return "static_assert"
        if re.search(rb"no matching function",err):
            return "no_match"
        return "other_diagnostic"
    return "tool_error"

def expected(name):
    if CASES[name][0]:
        return "accept"
    return "static_assert" if name=="reject_assert" else "no_match"

def run_all(kind,trial,out):
    if out.exists():
        raise ValueError("refuse overwrite")
    data=dict(format=1,kind=kind,scripts=stamp(),
              sources={k:digest(v.encode()) for k,(_,v) in CASES.items()},tools={})
    for name,cmd in commands(kind,trial).items():
        clang=name in {"apple","clang"}
        ident=identity(cmd,clang)
        report=data["tools"][name]=dict(compiler=ident,cases={})
        summary=Counter()
        with TemporaryDirectory() as temp:
            for dialect in DIALECTS:
                row=report["cases"][dialect]={}
                for key,(valid,source) in CASES.items():
                    args=[dialect,"-fsyntax-only","-fno-color-diagnostics" if clang else "-fdiagnostics-color=never"]
                    if not clang:
                        args+=["-fchecking=1","-fconcepts-diagnostics-depth=4"]
                    proc=run([*cmd,*args,"-x","c++","-"],input=source.encode(),
                             stdout=PIPE,stderr=PIPE,cwd=temp,timeout=15,env={
                                 "LC_ALL":"C","PATH":"/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin",
                                 "TMPDIR":temp})
                    what=classify(proc.returncode,proc.stderr)
                    row[key]=dict(rc=proc.returncode,result=what,stderr=digest(proc.stderr))
                    summary[what]+=1
                    if (what!=expected(key) and what!="ice_hash" or name=="trial" and what=="ice_hash") and dialect==DIALECTS[0]:
                        print(name,key,what,proc.stderr[:240],flush=True)
        print(name,ident["version"],dict(summary),flush=True)
    data=json.dumps(data,indent=2,sort_keys=True).encode()+b"\n"
    with out.open("xb") as f:
        f.write(gzip.compress(data,mtime=0))


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("kind",choices=("arm","linux","trial"))
    cli.add_argument("out",type=Path)
    cli.add_argument("--trial",type=Path)
    opt=cli.parse_args()
    run_all(opt.kind,opt.trial,opt.out)
