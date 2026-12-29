#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Record an independent lab3 build. Inspect both .deb files without installing them."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import gzip
import json
import subprocess
import sys
import tarfile
from io import BytesIO

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"experiments/focus"))
from debug_modes import sections

NAMES=("cp-gimplify.cc","files.cc","incpath.cc","lex.cc","macro.cc","mkdeps.cc","parser.cc")


def digest(data):
    return sha256(data).hexdigest()


def file(path):
    with path.open("rb") as f:
        return sha256(f.read()).hexdigest()


def binary(path):
    # No extraction into the source or build directory. Store only digests.
    raw=subprocess.check_output(["ar","p",path,"data.tar.xz"])
    names={}
    with tarfile.open(fileobj=BytesIO(raw),mode="r:xz") as archive:
        for obj in archive:
            if not obj.isfile():
                continue
            name=obj.name.removeprefix("./")
            if name in names:
                raise ValueError("duplicate file")
            data=archive.extractfile(obj).read()
            names[name]=digest(data)
            if name=="usr/lib/igcc-lab/cc1plus":
                text,=sections(data)[".text"]
    return dict(deb=file(path),cc1plus=names["usr/lib/igcc-lab/cc1plus"],text=text,
                client=names["usr/bin/igcc-lab-launch"],files=names)


def capture(o):
    before=binary(o.deb)
    rebuilt,=list((o.build/"dist").glob("*.deb"))
    after=binary(rebuilt)
    changed=sorted(k for k in before["files"].keys()|after["files"].keys()
                   if before["files"].get(k)!=after["files"].get(k))
    for record in (before,after):
        record["files"]=len(record["files"])
    folder=o.build/"combined"
    units={k:file(folder/k) for k in NAMES}
    out=dict(format=1,script=file(Path(__file__)),source=file(o.source),original=before,
             rebuilt=after,changed=changed,units=units,before_bolt=file(folder/"cc1plus"),
             profile=file(o.build.parent/"profiles/editor.fdata"),
             profdata=file(o.build/"native/compiler.profdata"))
    def load(suffix):
        return Path(str(o.run)+"-"+suffix).read_bytes()
    out["demo"]=json.loads(load("demo.json"))
    for key in ("smoke","clock","dialects","dialects-edit"):
        out[key]=json.loads(gzip.decompress(load(key+".json.gz")))
    return out


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for k in ("deb","source","build","run","output"):
        cli.add_argument(k,type=Path)
    args=cli.parse_args()
    data=capture(args)
    print("different files",data["changed"],"same text",data["original"]["text"]==data["rebuilt"]["text"])
    with args.output.open("xb") as out:
        out.write(gzip.compress((json.dumps(data,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
