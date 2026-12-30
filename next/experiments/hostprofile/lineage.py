#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit the two BOLT builds without embedding filenames from the test machine."""
from argparse import ArgumentParser
from hashlib import file_digest
from pathlib import Path
import subprocess

from time_host import HERE, digest, layout, require, save


FILES = ("lineage.py","targets.py","../layout/train","../retrain/train","../layout/optimize","../plain/build",
         "../../tools/standard.cc")
JSONCPP = "f93b6dd7ce796b13d02c108bc9f79812245a82e577581c4c9aabe57075c90ea2"


def scripts():
    return {path:digest((HERE/path).read_bytes()) for path in FILES}


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def check(folder, name, expected):
    rows = (folder/name).read_text().splitlines()
    require(len(rows)==len(expected), "manifest length")
    out = []
    for row, path in zip(rows,expected):
        h, saved = row.split("  ",1)
        require((folder/saved).resolve()==path.resolve() and sha(path)==h, "manifest file")
        out.append(h)
    return out


def summary(path):
    rows = path.read_bytes().splitlines(keepends=True)
    require(len(rows)>0 and all(row.endswith(b"\n") for row in rows), "profile rows")
    return dict(rows=len(rows),raw=sha(path),sorted=digest(b"".join(sorted(rows))))


def profile(bundle, native, fresh, dest, workers):
    prior = bundle/"profiles/cc1plus.fdata"
    version = bundle/"distfiles/libjsoncpp_1.9.6.orig.tar.gz"
    merged = fresh/"cpp.fdata"
    inputs = check(fresh, "profile.sha256",
                   [native,prior,HERE/"../../tools/standard.cc",version,merged])
    raw = sorted((fresh/"profiles").glob("cc1plus.fdata*"))
    require(len(raw)==4 and "Profile from 4 files merged." in (fresh/"merge.log").read_text(),
            "incomplete training")
    again = subprocess.run(["merge-fdata-19", *raw], capture_output=True,check=True,timeout=60)
    require(digest(again.stdout)==inputs[-1],"cannot reproduce merged profile")
    require((dest/"variant").read_text()=="default\n","unexpected BOLT optimizations")
    tuned = check(dest,"tuned.sha256",[native,merged,dest/"cc1plus"])
    return dict(workers=workers,source=inputs,tuned=tuned,merged=summary(merged),
                parts=[summary(p) for p in raw],layout=layout((dest/"optimize.log").read_text()))


def collect(work,plain,v3,trained,repeat):
    bundle = work/"bundle"
    data = {}
    for variant, native, base, dest, workers in (
            ("generic",plain/"original/cc1plus",plain,plain/"current",2),
            ("wide",v3/"cc1plus",trained,trained/"bolt",1)):
        data[variant] = profile(bundle,native,base/"fresh",dest,workers)
        probe = repeat/variant
        data[variant+"_repeat"] = profile(bundle,native,probe/"fresh",probe/"bolt",1)
    return dict(format=1,scripts=scripts(),profiles=data)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    for option in ("work","plain","v3","trained","repeat","output"):
        p.add_argument(option,type=Path)
    o = p.parse_args()
    require(not o.output.exists(),"existing report")
    report = collect(o.work,o.plain,o.v3,o.trained,o.repeat)
    save(o.output,report)
