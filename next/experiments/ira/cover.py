#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Test second-pass branches missed by the short Qt timing workloads."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess

from time_ira import HERE, SPEC
from time_trim import SPEC as TRIM
from trials import ENV, Job, TOOL, compiler, digest, invoke, require, save

OPTIONS={"speed":["-O2","-fPIC"],"size":["-Os","-fno-omit-frame-pointer"],
         "debug":["-O0","-fexpensive-optimizations","-g"]}
LABELS=("exp2",*SPEC.sides,*TRIM.sides[1:],"count")


def fixture():
    return dict(format=1,source=digest((HERE/"paths.cc").read_bytes()),options=OPTIONS,
                script=digest(Path(__file__).read_bytes()))


def run(folder,driver):
    result=dict(**fixture(),compiler=compiler(driver),reference=compiler(TOOL),cases={})
    source=folder/"paths.cc"
    source.write_bytes((HERE/"paths.cc").read_bytes())
    for name,opts in OPTIONS.items():
        job=Job(folder,source,folder,["-std=c++17",*opts],0)
        case=result["cases"][name]=dict(products={},exits={})
        for mode in LABELS:
            product,counts=invoke(SPEC,job,driver,mode)
            product.success()
            if counts is not None:
                case["counts"]=counts
            require(not product.diagnostics,"unexpected warning")
            if mode=="exp2":
                ref=product
            product.check(ref)
            case["products"][mode]=product.signatures()
            exe=folder/"test"
            subprocess.run([TOOL,job.obj,"-o",exe],cwd=folder,env=ENV,check=True,timeout=30)
            codes=[]
            for n in (0,1,2,7):
                p=subprocess.run([exe,*["arg"]*n],cwd=folder,env=ENV,capture_output=True,timeout=5)
                require(not p.stdout and not p.stderr and 0<=p.returncode<211,"program")
                codes.append(p.returncode)
            case["exits"][mode]=codes
        require(all(v==case["exits"]["exp2"] for v in case["exits"].values()),"program changed")
        print(name,codes,case["counts"],flush=True)
    return result


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("compiler",type=Path)
    p.add_argument("result",type=Path)
    a=p.parse_args()
    with TemporaryDirectory() as root:
        save(a.result,run(Path(root).resolve(),a.compiler.resolve()))
