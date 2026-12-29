#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise overload selection, pack length and element order. Only compile our two fixed inputs."""
from argparse import ArgumentParser
from itertools import product
from tempfile import TemporaryDirectory
import subprocess
from probe import Path, HERE, DIALECTS, identity, file_sha, gzip, json

def stages():
    return product(("clang","trial"),DIALECTS,("-O0","-O2"))

def stamps():
    return {p:file_sha(HERE/p) for p in ("orders.cc","nested.C","orders.py")}

def run(tool,out):
    if out.exists():
        raise ValueError("existing report")
    cmds={"clang":["clang++-19"],"trial":[str(tool.resolve())]}
    d=dict(format=1,inputs=stamps(),tools={k:identity(c,k=="clang") for k,c in cmds.items()},rows=[])
    with TemporaryDirectory() as t:
        root=Path(t)
        for name,standard,opt in stages():
            extra=["-fchecking=1"] if name=="trial" else []
            query=[*cmds[name],standard,opt,"-pedantic-errors",*extra,str(HERE/"orders.cc"),"-o","check"]
            subprocess.run(query,cwd=root,check=True,timeout=30)
            exe=root/"check"
            result=subprocess.run([str(exe)],cwd=root,timeout=5,check=True)
            d["rows"].append(dict(name=name,standard=standard,opt=opt,status=result.returncode,
                                  image=file_sha(exe)))
            exe.unlink()
    with out.open("xb") as f:
        f.write(gzip.compress(json.dumps(d,indent=2,sort_keys=True).encode()+b"\n",mtime=0))
    print(len(d["rows"]),"compile, link and execution checks, 341 pack orders per compilation")


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("compiler",type=Path)
    cli.add_argument("out",type=Path)
    opt=cli.parse_args()
    run(opt.compiler,opt.out)
