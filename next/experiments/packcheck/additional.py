#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check 341 pack combinations, both compiler identities and the independent syntax inputs."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import gzip
import json
import re
import subprocess
import sys

from verify import HERE, RESULTS, digest, file_sha, need, check
from generate import UNIT, PIN
import orders

LANG=HERE.parent/"language"


def report(kind):
    return json.load(gzip.open(RESULTS/(kind+".json.gz")))


def ordered(data,tools):
    need(data["format"]==1 and data["inputs"]==orders.stamps() and data["tools"]==tools,
         "wrong executable or program source")
    need([(r["name"],r["standard"],r["opt"]) for r in data["rows"]]==list(orders.stages()),
         "incomplete matrix")
    need(all(type(r["status"]) is int and r["status"]==0 and re.fullmatch("[a-f0-9]{64}",r["image"])
             for r in data["rows"]),"execution")
    return len(data["rows"])


def changes(a,b):
    need(a.keys()==b.keys(),"case list")
    return {k:[field for field in ("rc","status","stderr","stdout") if a[k][field]!=b[k][field]]
            for k in a if a[k]!=b[k]}


def verify_all(source=None):
    table=check(source)
    ids=json.loads((RESULTS/"identity.json").read_bytes())
    need(file_sha(HERE/"constraint.patch")==ids["patch"],"patch")
    if source:
        need(file_sha(source/UNIT)==PIN,"unexpected input for patch")
        p=subprocess.run(["patch","-s","-f","-F0","-o","-",str(source/UNIT)],
                         input=(HERE/"constraint.patch").read_bytes(),capture_output=True,check=True)
        need(digest(p.stdout)==ids["replacement"],"patch and experiment differ")
    need(table["trial"]["counts"]=={"correct":90} and table["gnu"]["counts"]=={"ice":78,"correct":12},
         "reproducer or trial changed")
    tools={k:d["compiler"] for r in ("linux","arm","trial") for k,d in report(r)["tools"].items()}
    paths={"orders":RESULTS/"orders.json.gz","exp2":RESULTS/"syntax-exp2.json.gz",
           "trial":RESULTS/"syntax-trial.json.gz","homebrew":LANG/"results/arm64.syntax.gz"}
    need(ids["additional"]=={k:digest(gzip.decompress(p.read_bytes())) for k,p in paths.items()},
         "additional data")
    count=ordered(report("orders"),{k:tools[k] for k in ("trial","clang")})
    print(count,"compiled, linked and executed programs")
    matrix={}
    for k in ("exp2","trial","homebrew"):
        subprocess.run([sys.executable,"-B",LANG/"syntax.py",paths[k]],check=True)
        d=json.load(gzip.open(paths[k]))
        need(d["compiler"]["cc1plus"]==tools[k]["image"] and
             d["compiler"]["target"]==tools[k]["target"],"syntax tool")
        matrix[k]=d["cases"]
        need(Counter(r["status"] for r in matrix[k].values())==
             {"accept":788,"diagnostic":635,"depth":1,"unimplemented":1},"classification")
    need(not changes(matrix["exp2"],matrix["trial"]),"new syntax differences")
    diff=changes(matrix["exp2"],matrix["homebrew"])
    need(len(diff)==3 and all(r==["stderr"] for r in diff.values()),"cross-host differences")
    print("No changed x86 syntax results. Cross-host stderr hashes differ in",sorted(diff))


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--source",type=Path)
    verify_all(cli.parse_args().source)
