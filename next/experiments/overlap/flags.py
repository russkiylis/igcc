#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reconstruct both -g0 recipes before comparing timings from different experiments."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import shlex
from tempfile import TemporaryDirectory

from app_overlap import b, digest, need


def record(folder):
    return {r["output"]:shlex.split(r["command"])[1:] for r in json.loads(
        (folder/"compile_commands.json").read_text())}


def run(root,archive):
    b.qml.ENV.update(QT_HASH_SEED="0",LC_ALL="C.UTF-8")
    src=b.extract(root,archive)
    folder=root/"build"
    b.configure(folder,src,b.CXX,False)
    empty=record(folder)
    old=digest(json.dumps(empty,sort_keys=True).replace(str(root),"<ROOT>").encode())
    _,no=b.setup(root,folder,src,b.CXX,None,"none")
    off=record(folder)
    _,yes=b.setup(root,folder,src,b.CXX,None,"default")
    normal=record(folder)
    need(len(empty)==25 and empty.keys()==off.keys()==normal.keys(),"different sources")
    differences=set()
    for k,a in empty.items():
        x,y=off[k],normal[k]
        need(x.count("-g0")==1 and ["-g" if s=="-g0" else s for s in x]==y,"different debug controls")
        drop=[arg for arg in a if arg not in x]
        add=[arg for arg in x if arg not in a]
        need([arg for arg in a if arg not in drop]==[arg for arg in x if arg not in add] and
             all(s.startswith("-D") and len(s)<96 and "/" not in s for s in drop+add),"unexpected flags")
        differences.add((tuple(drop),tuple(add)))
    print("empty -> Debug",sorted(differences),flush=True)
    return dict(format=1,script=digest(Path(__file__).read_bytes()),scripts=b.scripts(),
                options=dict(empty=old,none=no,default=yes),source=b.prefixes.ARCHIVE_SHA,
                count=len(empty),differences=sorted(differences))


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("out",type=Path)
    opts=cli.parse_args()
    need(not opts.out.exists(),"existing output")
    with TemporaryDirectory() as tmp:
        doc=run(Path(tmp).resolve(),opts.archive)
    with opts.out.open("xb") as out:
        out.write(gzip.compress((json.dumps(doc,sort_keys=True)+"\n").encode(),mtime=0))
