#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build an isolated experiment using a verified lab3 package and an alternate cc1plus."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import os
import shutil
import subprocess

VERSION="0.5.1~dw1"
LAB3="e02a2c0f02859fda0ddb8bccd5624bc96077fc7f9e88ea466887ba33a4102e0c"
ENGINE="2945f1f48e9e5c40f193ffac9ba63015c8db36b99078b354f3187e0f56c03f0c"
CLIENT="bfad5f4fbf28eb1d48497fecfeae987543dee4f256e2e038b65b831e4a006764"
BASE={
    "workers.py":"771280a3d7ed449a61f88596f278e9da5b4fbaa39f5b80cf90741518b6508c37",
    "planner.py":"6a18f7f17f93c5824b7e3b70cbd82d97a92a21ebca4b2d638dae926bc2999f21",
    "session.py":"bf09a47e86b200e7139a666deb15d427e813701a3564db6f8452bc281e865cc5",
}
# This is only for the edit command. QML units generated in the build
# directory and all -g3 combinations retain their lab3 classification.
CHANGES={
    "planner.py":("    if debug:\n        return single, ()",
                  '    if debug and (inside or "-g3" in flags):\n        return single, ()'),
    "session.py":('"0.5.1~lab3"','"'+VERSION+'"'),
    "workers.py":("""            self.parent = Branch(job, engine).__enter__()""",
                  """            if any(a.startswith("-g") and a != "-g0" for a in task.flags):
                # Let the same GCC driver pick the requested assembler DWARF mode.
                from focus import SingleFile
                self.parent = SingleFile(job, engine).__enter__()
            else:
                self.parent = Branch(job, engine).__enter__()"""),
}


def need(ok,msg):
    if not ok:
        raise ValueError(msg)


def digest(data):
    return sha256(data).hexdigest()


def transform(name,data):
    old,new=CHANGES[name]
    need(digest(data)==BASE[name] and data.count(old.encode())==1,"lab3 input "+name)
    result=data.replace(old.encode(),new.encode())
    compile(result,name,"exec")
    return result


def stage(archive,engine,root):
    need(os.geteuid()!=0 and not root.exists() and not root.is_symlink(),"expected new private directory")
    need(digest(archive.read_bytes())==LAB3,"not the lab3 package")
    need((engine/"cc1plus").is_file() and os.access(engine/"cc1plus",os.X_OK),"missing alternate engine")
    root.mkdir(mode=0o700)
    subprocess.run(["dpkg-deb","-x",archive,root],check=True)
    prefix=root/"usr/lib/igcc-lab"
    cc=prefix/"cc1plus"
    need(cc.resolve()==cc and digest(cc.read_bytes())==ENGINE,"unexpected engine")
    need(digest((root/"usr/bin/igcc-lab-launch").read_bytes())==CLIENT,"unexpected client")
    for name in CHANGES:
        path=prefix/name
        need(path.resolve()==path,"unexpected script")
        path.write_bytes(transform(name,path.read_bytes()))
    shutil.copyfile(engine/"cc1plus",cc)
    need(os.access(cc,os.X_OK) and subprocess.check_output([prefix/"cxx","-print-prog-name=cc1plus"],
         text=True).strip()==str(cc),"wrong experimental cc1plus")
    print("internal",VERSION,"cc1plus",digest(cc.read_bytes()),flush=True)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for arg in ("archive","engine","image"):
        cli.add_argument(arg,type=Path)
    opts=cli.parse_args()
    os.umask(0o077)
    stage(opts.archive,opts.engine,opts.image.absolute())
