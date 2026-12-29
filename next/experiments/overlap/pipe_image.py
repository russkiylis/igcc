#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Make a local test image against the recorded DWARF prototype."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import shutil

HERE=Path(__file__).resolve().parent
ORIGINAL="0.5.1~dw1"
VERSION="0.5.1~pipe1"
HASH="19ac8114606853f83bfea2acfd9dc82f8ddf7c5edd426b40c2a76cd28788d21d"
BASE={
    "editor.py":"a56c507c7883ad282c05cdc3d5383ace2ba0a2aa3d66582192f503b98fa18d31",
    "focus.py":"a40193c875e99ab17d901e3f349dbdc6a2e942ab35c3a68c4a7e61082d1b1da7",
    "session.py":"053bed68fc958776879c5774eefca5b6eb275514bf9cef6eabbdc1ace2fcf63d",
}
POLICY="""                # Give one active source the spare lane. Do not start a
                # second early assembler while any other lane is busy.
                lane.overlap = (len(self.all) > 1 and single and
                                not any(other.busy for other in self.all))
                lane.busy = True"""
CHANGE="""        if editing and getattr(self, "overlap", False):
            from pipeline import compile_one
            value = compile_one(p)
            if value.status == 0:
                # The public report counts everything after cc1plus in
                # assemble_ns, including the final byte comparison.
                value.detail["assemble_ns"] += value.detail["compare_ns"]
        else:
            value = p.compile()"""
CHANGES={
    "editor.py":("                lane.busy = True",POLICY),
    "focus.py":("        value = p.compile()",CHANGE),
    "session.py":('"'+ORIGINAL+'"','"'+VERSION+'"'),
}


def need(ok,msg):
    if not ok:
        raise ValueError(msg)


def digest(data):
    return sha256(data).hexdigest()


def replace(data,old,new):
    need(data.count(old)==1,"expected a single hook")
    return data.replace(old,new)


def transform(name,data):
    need(digest(data)==BASE[name],"unknown input "+name)
    new=replace(data.decode(),*CHANGES[name])
    compile(new,name,"exec")
    return new.encode()


def pipeline():
    value=(HERE/"pipeline.py").read_text()
    value=replace(value,'sys.path.insert(0,str(HERE.parent/"focus"))\n',"")
    compile(value,"pipeline.py","exec")
    return value.encode()


def make(src,out):
    need(os.geteuid()!=0 and not out.is_symlink() and not out.exists() and src not in out.parents,
         "expected a new directory")
    old=src/"usr/lib/igcc-lab"
    need(digest((old/"cc1plus").read_bytes())==HASH,"wrong previous engine")
    need(all(not p.is_symlink() for p in src.rglob("*")),"symlink in image")
    generated={k:transform(k,(old/k).read_bytes()) for k in BASE}
    shutil.copytree(src,out)
    new=out/"usr/lib/igcc-lab"
    for k,data in generated.items():
        (new/k).write_bytes(data)
    with (new/"pipeline.py").open("xb") as f:
        f.write(pipeline())
    print(VERSION,HASH,flush=True)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("image",type=Path)
    cli.add_argument("out",type=Path)
    o=cli.parse_args()
    os.umask(0o077)
    make(o.image.resolve(strict=True),o.out.absolute())
