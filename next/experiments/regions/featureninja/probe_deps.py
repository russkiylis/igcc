#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnose Ninja's dependency representation. Never output file names or raw text."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import chdir
import json
from pathlib import Path
import subprocess
import sys


def counts(text,targets=None):
    result = Counter()
    header = Path.cwd()/"qt6/QtCore/qtcore-config.h"
    seen = set()
    for block in text.strip().split("\n\n"):
        head,*lines = block.splitlines()
        name,count = head.split(": #deps ",1)
        result["entries"] += 1
        result["valid"] += "(VALID)" in head
        result["unique"] += name not in seen
        seen.add(name)
        paths = [line.strip() for line in lines]
        result["length"] += len(paths)==int(count.split(",",1)[0])
        result["pch"] += any(".gch" in p for p in paths)
        result["literal"] += str(header) in paths
        choices = [Path(p) for p in paths if p.endswith("/qtcore-config.h")]
        if not choices:
            rule = (targets or {}).get(name,"")
            result["extra"] += 1
            result["extra_app"] += name=="app"
            result["extra_link"] += rule.startswith("CXX_EXECUTABLE_LINKER__app_")
            result["extra_archive"] += name=="libcommands.a"
            result["extra_build"] += name=="build.ninja"
            result["extra_reconfigure"] += rule=="RERUN_CMAKE"
            result["extra_probe"] += any(Path(p).name=="probe.o" for p in paths)
            result["extra_library"] += any(Path(p).name=="libcommands.a" for p in paths)
            result["extra_objects"] += sum(p.endswith(".cpp.o") for p in paths)
            result["extra_length"] += len(paths)
        result["header"] += bool(choices)
        result["absolute"] += any(p.is_absolute() for p in choices)
        result["resolved"] += any(p.resolve()==header for p in choices)
        result["same_inode"] += any(p.exists() and p.samefile(header) for p in choices)
        result["relative_parent"] += any(".." in p.parts for p in choices)
    return dict(result)


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("work",type=Path)
    args = cli.parse_args()
    try:
        with chdir(args.work):
            text = subprocess.run(["ninja","-t","deps"],env={"PATH":"/usr/bin:/bin","LC_ALL":"C"},
                                  timeout=30,capture_output=True,check=True,text=True).stdout
            raw = subprocess.run(["ninja","-t","targets","all"],
                                 env={"PATH":"/usr/bin:/bin","LC_ALL":"C"},
                                 timeout=30,capture_output=True,check=True,text=True).stdout
            targets = dict(line.rsplit(": ",1) for line in raw.splitlines() if ": " in line)
            print(json.dumps(counts(text,targets),sort_keys=True))
    except Exception as exc:
        print("Graph diagnostic refused",type(exc).__name__,file=sys.stderr)
        sys.exit(2)
