#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read a completed offline build. Compare it with the asset and with the checked-in sources."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path

import bundle as b
from bundle import HERE, NEXT, need, sha
from hashlib import sha256

RESULT=HERE/"results/rebuild.json"
DEB=b.PUBLIC+".deb"
RAW=b.NAME+".deb"
SOURCE=b.SOURCENAME+".tar.xz"


def meta():
    data=json.loads((HERE/"results/package.json").read_bytes())
    trial=json.load(gzip.open(NEXT/"experiments/angle/results/first.json.gz"))
    return data,trial


def scripts():
    return {"isolate":sha(HERE/"isolate"),"repeat":sha(NEXT/"headers/repeat"),
            "verifier":sha(Path(__file__))}


def baseline(work):
    # Compare the unmodified build stage with the earlier lab5 reconstruction.
    # Later C++ units live outside this directory and are checked separately.
    folder=work/"native/optimized/gcc"
    obj={str(p.relative_to(folder)):sha(p) for p in folder.rglob("*.o") if p.is_file()}
    manifest=json.dumps(obj,sort_keys=True,separators=(",",":")).encode()
    return dict(count=len(obj),objects=sha256(manifest).hexdigest(),native=sha(folder/"cc1plus"),
                options=sha(folder/"checksum-options"))


def collect(directory,dist):
    src=directory/"src"
    work=directory/"work"
    binary=work/"dist"/RAW
    native=work/"angle1/next"
    cpp=work/"angle1/src/compiler/lab5"
    need((directory/"igcc-reproduction").is_file() and not binary.samefile(dist/DEB),"separate output")
    files={str(f.relative_to(src)):sha(f) for f in src.rglob("*") if f.is_file() and f.name!="SHA256SUMS"}
    need((src/"SHA256SUMS").read_text()==b.signature(files),"unpacked inputs")
    need((src/"binary.sha256").read_text()==b.signature({RAW:sha(binary)}),"rebuild target")
    with binary.open("rb") as r,(dist/DEB).open("rb") as old:
        while True:
            part=r.read(1<<20)
            need(part==old.read(1<<20),"different deb contents")
            if not part:
                break
    return dict(format=1,base=baseline(work),source=sha(dist/SOURCE),asset=sha(dist/DEB),rebuild=sha(binary),
                manifest=sha(src/"SHA256SUMS"),count=len(files),scripts=scripts(),
                before=sha(native/"cc1plus"),after=sha(native/"bolt/cc1plus"),
                units={str(f.relative_to(cpp)):sha(f) for f in cpp.rglob("*.cc")})


def verify(d):
    data,trial=meta()
    old=json.loads((NEXT/"headers/results/rebuild.json").read_bytes())["repeat"]
    expected={k:old[k] for k in ("objects","options","count")}
    expected["native"]=old["compiler"]["native"]
    need(d["base"]==expected and d["base"]["count"]==798,"base compiler build differs")
    originals=data["source"]
    units={k.removeprefix("compiler/lab5/"):h for k,h in originals.items() if k.startswith("compiler/lab5/")}
    units["libcpp/lex.cc"]=trial["lexical"]
    raw=b.signature({RAW:data["assets"][DEB]}).encode()
    entries={**originals,**b.DATA,"binary.sha256":sha256(raw).hexdigest()}
    need(d["format"]==1 and d["source"]==data["assets"][SOURCE] and
         d["asset"]==d["rebuild"]==data["assets"][DEB] and d["scripts"]==scripts(),
         "different recipe or output")
    need(d["manifest"]==sha256(b.signature(entries).encode()).hexdigest() and
         d["count"]==len(entries) and d["units"]==units and len(units)==9,"rebuild files")
    need(d["before"]==trial["original"] and
         d["after"]==trial["compiler"]["angle"]["cc1plus"]==data["files"]["usr/lib/igcc-lab/cc1plus"],
         "different compiler")
    print(d["count"],"source inputs, 798 base objects, nine C++ units, pre/post BOLT compiler and deb verified")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--build",type=Path)
    p.add_argument("--dist",type=Path)
    p.add_argument("--out",type=Path)
    options=p.parse_args()
    if options.build:
        need(options.dist and options.out,"need --dist and --out")
        obj=collect(options.build,options.dist)
        verify(obj)
        with options.out.open("x") as output:
            output.write(json.dumps(obj,sort_keys=True,indent=2)+"\n")
    else:
        verify(json.loads(RESULT.read_bytes()))
