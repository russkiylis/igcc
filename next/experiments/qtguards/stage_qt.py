#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepare an opt-in, temporary test runtime without installing or modifying lab4."""
from hashlib import sha256
from pathlib import Path
import shutil
import sys

HERE=Path(__file__).resolve().parent
NEXT=HERE.parents[1]
sys.path.insert(0,str(NEXT/"debug"))
import stage

LIB=Path("usr/lib/igcc-lab")
LAUNCH=Path("usr/bin/igcc-lab-launch")
OLD="            task,pair = routes_for(*decode(row,folder,check))"
NEW="            task,pair = choices(*decode(row,folder,check),routes_for)"


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def transform(src):
    stage.need(src.count(OLD)==1 and src.count("import routes\n")==1,"unexpected planner")
    return src.replace("import routes\n","import routes\nfrom route import choices\n").replace(OLD,NEW)


def build(release,compiler,dest):
    stage.need(not dest.exists() and not dest.is_symlink(),"destination exists")
    stage.need((release/LAUNCH).is_file() and compiler.is_file(),"expected local compiler and client")
    hashes=stage.hashes()
    for key in hashes:
        stage.need(sha(release/LIB/key)==hashes[key],"lab4 runtime mismatch "+key)
    dest.mkdir(mode=0o700)
    (dest/LAUNCH.parent).mkdir(parents=True)
    shutil.copy2(release/LAUNCH,dest/LAUNCH)
    out=dest/LIB
    out.parent.mkdir(parents=True)
    stage.stage(out)
    for file in ("cxx","nested"):
        shutil.copy2(release/LIB/file,out/file)
    (out/"cc1plus").symlink_to(compiler.resolve(strict=True))
    planner=out/"planner.py"
    planner.write_text(transform(planner.read_text()))
    shutil.copyfile(HERE/"route.py",out/"route.py")
    return {k:sha(out/k) for k in (*hashes,"cxx","nested","route.py")}
