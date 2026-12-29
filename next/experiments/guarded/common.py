# SPDX-License-Identifier: GPL-3.0-or-later
"""Only run these compiler experiments on controlled, non-changing inputs."""
from hashlib import sha256
import gzip
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
NEXT=HERE.parents[1]
sys.path[:0]=[str(NEXT/p) for p in ("debug/runtime","launch","lab","experiments/resume","experiments/watch")]
from pipeline import Parser
from driver import Job,compiler,digest,require
from branch import REFERENCE

TOOLS=("debug/runtime/pipeline.py","debug/runtime/planner.py","launch/routes.py",
       "launch/workers.py","experiments/watch/branch.py","experiments/resume/driver.py")


def scripts(script):
    paths=[NEXT/p for p in TOOLS]+[HERE/"common.py",Path(script)]
    return {str(p.relative_to(NEXT)):digest(p.read_bytes()) for p in paths}


def initial(tool,script):
    return dict(format=1,inputs=scripts(script),compiler=compiler(tool),reference=compiler(REFERENCE))


def save(doc,path):
    raw=(json.dumps(doc,separators=(",",":"),sort_keys=True)+"\n").encode()
    require(not re.search(rb"/(?:work|home|tmp|Users|Volumes)/|192\.168\.|ssh-ed25519",raw),"private report")
    with path.open("xb") as output:
        output.write(gzip.compress(raw,mtime=0))


def job(root,source,flags,target=None):
    data=source.read_bytes()[:8192]
    cut=data.index(b'"\n')+2
    return Job(root,source,root,list(flags),cut,target or "CMakeFiles/guard.dir/"+source.name+".o")


def input_id(path):
    return sha256(path.read_bytes()).hexdigest()
