#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate seven missing Qt includes for the 79-file Utils object comparison."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import probe as p
from driver import run

MOC=Path("/usr/lib/qt6/libexec/moc")
INPUTS={"moc_completingtextedit.cpp":"completingtextedit.h",**{
        name+".moc":name+".cpp" for name in ("crumblepath","fadingindicator","fancylineedit",
                                            "fancymainwindow","qtcolorbutton","wizard")}}
SCRIPTS=("build","inject.py","dwarf.mk","probe.py","../focus/focus.py","../focus/debug_modes.py",
         "../nested/trial.py","../watch/branch.py","../resume/driver.py","moc_utils.py")


def generate(root):
    jobs,_=p.group(root,"utils",79)
    sample=jobs[0]
    generated=sample.cwd/"src/libs/utils/Utils_autogen/include"
    p.need("-I"+str(generated) in sample.flags,"missing autogen directory")
    generated.mkdir(parents=True)
    args=iter(sample.flags)
    flags=[]
    for arg in args:
        if arg.startswith(("-I","-D")):
            flags.append(arg)
        elif arg=="-isystem":
            flags.append("-I"+next(args))
    files={}
    for output,original in INPUTS.items():
        source=sample.source.parent/original
        target=generated/output
        cpp=source.with_suffix(".cpp")
        p.need(any(job.source==cpp for job in jobs) and output.encode() in cpp.read_bytes(),
               "unexpected generated include")
        # These files are all included from a source file that already provides its declarations.
        result=run([MOC,*flags,"-i",source,"-o",target],sample.cwd)
        p.need(result.returncode==0 and target.is_file() and target.stat().st_size>0
               and not result.stdout,"moc failed for "+original)
        files[output]=dict(source=p.digest(source.read_bytes()),stderr=p.digest(result.stderr),
                           generated=p.digest(target.read_bytes()))
    print("generated",len(files),"moc includes",flush=True)
    return dict(tool=p.digest(MOC.read_bytes()),files=files)


def run_group(root,engine,archive):
    p.unpack(root,archive)
    includes=generate(root)
    # Some of the Utils sources use the optional Qt Core5Compat headers.
    # Catch incomplete SDKs before timing the group and the fresh references.
    jobs,_=p.group(root,"utils",79)
    for job in jobs:
        deps=run([p.REF,*job.flags,"-g","-E",job.source,"-o","/dev/null"],job.cwd)
        p.need(deps.returncode==0,(job.source.name,deps.stderr[-400:]))
    print("headers ready for",len(jobs),"sources",flush=True)
    doc=dict(format=1,compiler=p.compiler(engine/"nested"),reference=p.compiler(p.REF),moc=includes,
             archive=p.prefixes.ARCHIVE_SHA,scripts={k:p.digest((p.HERE/k).read_bytes()) for k in SCRIPTS})
    doc["runs"]=[p.collect(root,engine,"utils",79,"normal")]
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for k in ("archive","engine","out"):
        cli.add_argument(k,type=Path)
    opts=cli.parse_args()
    p.need(not opts.out.exists(),"existing output")
    with TemporaryDirectory() as tmp:
        document=run_group(Path(tmp).resolve(),opts.engine.resolve(strict=True),opts.archive)
    with opts.out.open("xb") as out:
        out.write(gzip.compress((json.dumps(document,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
