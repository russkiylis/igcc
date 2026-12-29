# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate ordinary archives and build-tree references with an independent GNU reader."""
from hashlib import sha256
from pathlib import Path
import shlex
import subprocess
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"archives"))
import timing_ar as prior
from timing_ar import LIBRARY, TOOLS, digest, qml, query, require

MODULE=HERE/"igcc-thin.cmake"
SIDES=("gnu","llvm","gnu-thin","llvm-thin")


def settings(folder,targets,side):
    if side in TOOLS:
        return prior.settings(folder,targets,side)
    ar,ranlib=TOOLS[side.removesuffix("-thin")]
    cmd=shlex.split(query(folder,"ninja","-t","commands",LIBRARY).splitlines()[-1])
    start=cmd.index(ar)
    end=cmd.index("&&",start)
    require(cmd[start+1:start+4]==["qc",LIBRARY,"--thin"] and cmd[end+1:end+3]==[ranlib,LIBRARY],
            ("unsupported archive creation flags",cmd[start:start+6],cmd[-5:]))
    members=cmd[start+4:end]
    require(sorted(members)==sorted(p for p in targets if p.startswith("CMakeFiles/sdktoolLib.dir/"))
            and len(members)==len(set(members))==23,"library inputs")
    return members


def check(folder,members,thin):
    path=folder/LIBRARY
    with path.open("rb") as f:
        require(f.read(8)==(b"!<thin>\n" if thin else b"!<arch>\n"),"wrong archive kind")
    if not thin:
        return prior.check_members(folder,members)
    listed=query(folder,"/usr/bin/ar","t",LIBRARY).splitlines()
    paths=[(folder/k).resolve(strict=True) for k in listed]
    require(paths==[folder/k for k in members] and all(k.is_file() for k in paths),"reference order")
    expected=sha256()
    for k in paths:
        expected.update(k.read_bytes())
    raw=subprocess.check_output(["/usr/bin/ar","p",LIBRARY],cwd=folder,env=qml.ENV,timeout=60)
    require(expected.hexdigest()==digest(raw),"referenced member data")
    return expected.hexdigest()
