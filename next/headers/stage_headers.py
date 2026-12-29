#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Populate a new, private trial image in the standalone benchmark filesystem."""
from argparse import ArgumentParser
import json
from pathlib import Path
import shutil
import subprocess
import sys

import assemble
from assemble import NEXT,need
from merge import digest

LAUNCH=Path("usr/bin/igcc-lab-launch")
LIB=Path("usr/lib/igcc-lab")
CLIENT="bfad5f4fbf28eb1d48497fecfeae987543dee4f256e2e038b65b831e4a006764"


def sha(path):
    return digest(path.read_bytes())


def stage(previous,compiler,destination):
    binary=compiler.resolve(strict=True)/"cc1plus"
    meta=(compiler/"tuned.sha256").read_text().splitlines()
    need(len(meta)==3 and meta[-1]==sha(binary)+"  cc1plus","expected measured BOLT result")
    inputs=(compiler.parent/"build.sha256").read_text().splitlines()
    files={Path(line.split()[1]).name:line.split()[0] for line in inputs}
    need(len(files)==len(inputs)==9 and files["cc1plus"]==meta[0].split()[0]
         and sha(compiler.parent/"cc1plus")==files["cc1plus"],"post-link input")
    need(sha(previous/LAUNCH)==CLIENT,"wrong native launcher")
    need(not destination.exists() and not destination.is_symlink(),"new trial path required")
    destination.mkdir(mode=0o700)
    lib=destination/LIB
    lib.parent.mkdir(parents=True)
    assemble.render(lib)
    (lib/"cc1plus").symlink_to(binary)
    (destination/LAUNCH.parent).mkdir()
    shutil.copy2(previous/LAUNCH,destination/LAUNCH)
    runtime=assemble.hashes()
    need(all(sha(lib/k)==v for k,v in runtime.items()),"corrupted runtime")
    for drv in assemble.DRIVERS:
        path=subprocess.check_output([lib/drv,"-print-prog-name=cc1plus"],text=True).strip()
        need(Path(path).samefile(binary),"incorrect compiler")
    version=subprocess.check_output([sys.executable,"-IB",lib/"entry.py","--version"],text=True).strip()
    need(version=="igcc-lab "+assemble.VERSION,"version")
    return dict(format=1,compiler=sha(binary),client=CLIENT,runtime=runtime,version=version,
                native=meta[0].split()[0],profile=meta[1].split()[0],files=files)


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    for name in ("previous","compiler","image","report"):
        parser.add_argument(name,type=Path)
    opt=parser.parse_args()
    need(not opt.report.exists(),"existing report")
    result=stage(opt.previous,opt.compiler,opt.image)
    with opt.report.open("x") as f:
        f.write(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(result["version"],result["compiler"])
