#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Witness a header alias whose bytes and inode stay fixed while GCC changes its output."""
from argparse import ArgumentParser
from contextlib import chdir
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from paths import select
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT),str(ROOT/"batch")]
import direct
import shared
from store import need

FLAGS = ["-std=gnu++20","-O0","-g","-fPIC","-frandom-seed=regions",
         "-Werror=date-time","-fdiagnostics-color=never"]
TRACE = {"IGCC_EXPERIMENT_REGIONS":"events","IGCC_EXPERIMENT_SEARCH":"search",
         "IGCC_EXPERIMENT_FEATURES":"features.log"}


def compile_unit(tool,src,inc,driver):
    env = dict(PATH="/usr/bin:/bin",LC_ALL="C",SOURCE_DATE_EPOCH="1750000000",
               TMPDIR=str(Path.cwd()),**TRACE)
    for name in TRACE.values():
        Path(name).unlink(missing_ok=True)
    flags = [*FLAGS,"-isystem"+str(inc)]
    if driver:
        args = [tool,*flags,"-c","-MD","-MF","file.d","-MT","file.o",src,"-o","file.o"]
    else:
        args = [tool,"-quiet","-nostdinc",*flags,"-MD","file.d","-MT","file.o",src,"-o","file.s"]
    result = subprocess.run(args,env=env,capture_output=True,stdin=subprocess.DEVNULL,timeout=60)
    need(not result.returncode and not result.stdout and not result.stderr,"tool refused fixture")
    deps = Path("file.d").read_bytes()
    names = direct.queries(Path("search").read_bytes())
    return tuple(names),deps,Path("file.o" if driver else "file.s").read_bytes()


def experiment(tool,driver=False):
    root = Path.cwd()
    inc = root/"include"
    inc.mkdir()
    src = root/"unit.cpp"
    header = root/"private.h"
    header.write_bytes(b"#define QT_FEATURE_sample 1\n")
    a,b = root/"left.h",root/"next.h"
    a.write_bytes(b'extern "C" const char where[] = __FILE__;\n')
    os.link(a,b)
    link = inc/"this-system-name-is-deliberately-longer-than-the-target.h"
    link.symlink_to("../left.h")
    src.write_text('#include "private.h"\n#include <'+link.name+'>\n')
    names,dep,old = compile_unit(tool,src,inc,driver)
    old_proof = direct.inspect(names,dep,header)
    # Keep depfile spellings. Path() alone would collapse ./ components.
    listed = dep[8:-1].replace(b"\\\n",b" ").split()
    original = select(names,listed,frozen=True)
    st = link.stat()
    link.unlink()
    link.symlink_to("../next.h")
    same = link.stat()
    need(st.st_ino==same.st_ino and st.st_dev==same.st_dev and a.read_bytes()==b.read_bytes(),
         "fixture drift")
    replay = shared._Batch(header,None).inspect(shared.Request(names,dep))
    rechecked = select(names,listed,frozen=True)
    _,new_dep,new = compile_unit(tool,src,inc,driver)
    need(old_proof==replay and original!=rechecked and dep!=new_dep and old!=new,
         "witness was not discriminating")
    need(all(bytes(p) in d and bytes(p) in obj for p,d,obj in ((a,dep,old),(b,new_dep,new))),
         "unexpected canonical path")
    return dict(output="object" if driver else "assembly",same_inode=True,same_bytes=True,
                earlier_inspection_accepted=True,path_check_refused=True,dependency_changed=True,
                output_changed=True)


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    tool = cli.add_mutually_exclusive_group(required=True)
    tool.add_argument("--frontend",type=Path,help="instrumented cross cc1plus")
    tool.add_argument("--driver",type=Path,help="instrumented native g++")
    cli.add_argument("--scratch",required=True,type=Path)
    args = cli.parse_args()
    try:
        os.umask(0o077)
        binary = (args.driver or args.frontend).resolve(strict=True)
        with TemporaryDirectory(dir=args.scratch.resolve(strict=True),prefix="igcc-names-") as tmp,chdir(tmp):
            print(json.dumps(experiment(binary,args.driver is not None),sort_keys=True))
    except Exception as exc:
        print("Path probe refused",type(exc).__name__,file=sys.stderr)
        sys.exit(2)
