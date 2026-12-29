#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the pre-selected GNU material in syntax-only mode without interpreting test directives."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest
from pathlib import Path
import gzip
import json
import re
import subprocess
from tempfile import TemporaryDirectory

from sample import RESULTS, digest, require, select, verify, save


def load_inputs():
    selection=gzip.decompress((RESULTS/"selection.json.gz").read_bytes())
    data=json.loads(selection)
    verify(data)
    return data,digest(selection)


def compiler(cmd):
    def query(s):
        return subprocess.check_output([*cmd,s],timeout=15).decode().strip()
    path=Path(query("-print-prog-name=cc1plus"))
    with path.open("rb") as fp:
        stamp=file_digest(fp,"sha256").hexdigest()
    return dict(target=query("-dumpmachine"),version=query("-dumpfullversion"),cc1plus=stamp)


def kind(rc,out):
    if rc not in (0,1) or re.search(
            rb"internal compiler error|please submit a (full )?bug report|segmentation fault|"
            rb"unrecognized command-line option|No such file or directory|Killed signal|"
            rb"cannot execute",out,re.I):
        return "error"
    if rc==1 and b"fatal error: template instantiation depth exceeds maximum" in out:
        return "depth"
    if b"fatal error:" in out:
        return "error"
    if rc==1 and b"sorry, unimplemented:" in out:
        return "unimplemented"
    if rc==0 and b"error:" not in out:
        return "accept"
    return "diagnostic" if rc==1 and b"error:" in out else "error"


def measure(archive,cmd,out):
    data,stamp=load_inputs()
    source,cases=select(archive)
    require(data==source and not out.exists(),"inputs or output")
    report=dict(format=1,selection=stamp,script=digest(Path(__file__).read_bytes()),
                compiler=compiler(cmd),cases={})
    require(report["compiler"]["version"]=="16.2.0","wrong compiler")
    with TemporaryDirectory() as tmp:
        for k,code in cases.items():
            run=subprocess.run([*cmd,*data["cases"][k]["flags"],"-fsyntax-only","-x","c++","-"],
                               input=code,capture_output=True,timeout=30,cwd=tmp,env={
                                   "PATH":"/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin",
                                   "TMPDIR":tmp,"LC_ALL":"C"})
            status=kind(run.returncode,run.stderr)
            report["cases"][k]=dict(status=status,rc=run.returncode,
                                     stdout=digest(run.stdout),stderr=digest(run.stderr))
            if status=="error":
                print("compiler error",k,run.stderr[:96],flush=True)
    save(out,report)
    check(out)


def check(path):
    data,stamp=load_inputs()
    d=json.load(gzip.open(path))
    require(d["format"]==1 and d["selection"]==stamp and
            d["script"]==digest(Path(__file__).read_bytes()) and
            d["compiler"]["version"]=="16.2.0" and
            re.fullmatch("[a-f0-9]{64}",d["compiler"]["cc1plus"]) and
            d["cases"].keys()==data["cases"].keys(),"inputs")
    totals=Counter()
    for k,x in d["cases"].items():
        require(x["status"] in {"accept","diagnostic","depth","unimplemented","error"} and type(x["rc"]) is int
                and all(re.fullmatch("[a-f0-9]{64}",x[f]) for f in ("stdout","stderr")),"observation")
        if x["status"]!="error":
            require(x["rc"]==int(x["status"]!="accept") and
                    (x["rc"]==0 or x["stderr"]!=digest(b"")),"classification")
        totals[x["status"]]+=1
    print(d["compiler"]["target"],len(d["cases"]),dict(totals))
    return d


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("report",type=Path)
    cli.add_argument("--archive",type=Path)
    cli.add_argument("--driver",default="g++-16")
    o=cli.parse_args()
    if o.archive:
        measure(o.archive,[o.driver],o.report)
    else:
        check(o.report)
