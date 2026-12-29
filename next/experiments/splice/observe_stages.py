#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Print only node kinds, coordinates and timing from two matched real compilations."""
from argparse import ArgumentParser
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
CORE=HERE.parent/"functions"
sys.path.insert(0,str(CORE))
from rebuild import TOOL,edit,group,run,unpack,require,compiler,digest


def plugin(root,src):
    top=root/"plugin"
    top.mkdir()
    shutil.copyfile(CORE/"build",top/"build")
    shutil.copyfile(HERE/src,top/"delta.cc")
    if src=="splice.cc":
        shutil.copyfile(HERE/"pause.inc",top/"pause.inc")
    binary=top/"delta.so"
    r=run(["bash",top/"build",TOOL,binary],root)
    require(not r.returncode and binary.is_file(),r.stderr[:1600])
    if r.stderr:
        print(r.stderr[:540],file=sys.stderr)
    return binary


def job(root,archive):
    unpack(root,archive)
    jobs,meta=group(root,"lua")
    j,=(j for j in jobs if j.source.name=="settings.cpp")
    return j,meta


def collect(root,archive):
    binary=plugin(root,"trace.cc")
    j,meta=job(root,archive)
    original=j.source.read_bytes()
    print(compiler(TOOL),digest(original),digest(binary.read_bytes()))
    for name,src in (("base",original),("pair",edit(edit(original,"value"),"loop"))):
        j.write(src)
        j.reset()
        log=root/(name+".log")
        cmd=j.command(TOOL,assembly=True)
        cmd[1:1]=[f"-fplugin={binary}",f"-fplugin-arg-delta-log={log}"]
        p=run(cmd,j.cwd)
        require(not p.returncode and not p.stderr and not p.stdout and log.is_file(),p.stderr[:850])
        print(name,digest(j.asm.read_bytes()),digest(j.dep.read_bytes()))
        raw=log.read_text()
        require(raw.count("\n")<1000,"oversized trace")
        print(raw,flush=True)


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    args=p.parse_args()
    with TemporaryDirectory() as tmp:
        collect(Path(tmp).resolve(),args.archive)
