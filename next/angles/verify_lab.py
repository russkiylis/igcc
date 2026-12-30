#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the lab6 deb, source release and recorded CLI results without installing a package."""
from argparse import ArgumentParser
import gzip
from hashlib import md5
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tarfile

import assemble_lab as lab
import bundle as b
import installed
from verify_angle import RESULTS as ANGLE, validate, pos, audit, digest, need, CLIENT, compiler, edits
sys.path.insert(0,str(lab.EXP/"pool"))
import verify_deb as pool
from deb_files import DOC,LIB,ar,members,CLIENT as LAUNCH

RESULTS=lab.HERE/"results"
PACKAGE=b.PUBLIC+".deb"
SOURCE=b.SOURCENAME+".tar.xz"
BIN="usr/bin/"
CONTROL=("Package: igcc-lab","Version: "+lab.VERSION,"Architecture: amd64",
         "Depends: igcc (= 0.5.0~exp2), python3 (>= 3.11), libc6 (>= 2.34), libssl3t64, cmake (>= 3.20), ninja-build")


def recipe():
    return {name:b.sha(p) for name,p in b.files().items()}


def expect(runtime):
    return {
        **{LIB+k:v for k,v in runtime.items()},
        **{BIN+k:digest(src) for k,src in lab.tools().items()},
        BIN+"igcc-lab":b.sha(lab.NEXT/"launch/igcc-lab"),LAUNCH:CLIENT,
        DOC+"README.md":b.sha(lab.HERE/"README.md"),
        DOC+"bench.md":b.sha(lab.NEXT/"lab/README.md"),
        **{DOC+k:b.sha(b.REPO/k) for k in ("COPYING","NOTICE.md")},
    }


def read_deb(path,runtime):
    need(subprocess.check_output(["ar","t",path]).decode().splitlines()==
         ["debian-binary","control.tar.xz","data.tar.xz"] and ar(path,"debian-binary")==b"2.0\n","deb members")
    with tarfile.open(fileobj=BytesIO(ar(path,"control.tar.xz")),mode="r:xz") as tar:
        meta={str(k):v.decode() for k,_,v in members(tar)}
    need(set(meta)=={"md5sums","control"},"unexpected maintainer script")
    for line in CONTROL:
        need(meta["control"].splitlines().count(line)==1,"Debian metadata")
    checks={}
    files={}
    info=[]
    directories=set()
    size=0
    with tarfile.open(fileobj=BytesIO(ar(path,"data.tar.xz")),mode="r:xz") as tar:
        for p,mode,data in members(tar):
            k=str(p)
            directories.update(str(path) for path in Path(k).parents if str(path)!=".")
            size+=(len(data)+1023)//1024
            executable=k.startswith(BIN) or k in {LIB+n for n in (*lab.BASE.DRIVERS,"cc1plus")}
            need(mode==(0o755 if executable else 0o644),"wrong mode "+k)
            files[k]=digest(data)
            checks[k]=md5(data,usedforsecurity=False).hexdigest()
            if k==DOC+"build-info":
                info=data.decode().splitlines()
            if k==DOC+"copyright":
                need(b"GPL-3.0-or-later" in data and b"GCC 16.2.0" in data,"licence")
    need([s for s in meta["control"].splitlines() if s.startswith("Installed-Size:")]==
         ["Installed-Size: "+str(size+len(directories))],"logical installed size")
    wanted=expect(runtime)
    need(files.keys()==wanted.keys()|{DOC+"build-info",DOC+"copyright"} and
         all(files[k]==v for k,v in wanted.items()),"installed byte manifest")
    rows=[s.split("  ",1) for s in meta["md5sums"].splitlines()]
    need(len(rows)==len(checks) and {k:v for v,k in rows}==checks,"Debian checksum table")
    need(info[:2]==["igcc-lab "+lab.VERSION,"GNU GCC 16.2.0"] and
         audit.REF+"  igcc-16-cc1plus" in info,"compiler provenance")
    for k,v in wanted.items():
        if k.startswith((LIB,BIN)):
            need(info.count(v+"  "+Path(k).name)==1,"build information "+k)
    return files


def sources(path,h):
    expected={**recipe(),**b.DATA,"binary.sha256":digest(b.signature({b.NAME+".deb":h}).encode())}
    expected["SHA256SUMS"]=digest(b.signature(expected).encode())
    actual={}
    with tarfile.open(path,mode="r|xz") as tar:
        for p,mode,data in members(tar):
            key=str(p.relative_to(b.SOURCENAME))
            need(mode==(0o755 if key=="rebuild" else 0o644),"source mode")
            actual[key]=digest(data)
    need(actual==expected,"different or missing corresponding source")
    return len(actual)


def assets(folder,runtime):
    result={k:b.sha(folder/k) for k in (PACKAGE,SOURCE)}
    for k,v in result.items():
        need((folder/(k+".sha256")).read_text()==b.signature({k:v}),"download checksum")
    files=read_deb(folder/PACKAGE,runtime)
    n=sources(folder/SOURCE,result[PACKAGE])
    print(len(files),"Debian files,",n,"source files")
    return result


def summarize(report,summary):
    ns={"__name__":"report_reader"}
    exec(compile(lab.reporter(),"igcc-lab-report","exec"),ns)
    total,_=ns["summarize"](report)
    need(total==summary and not total["failed"] and not total["different"],"report CLI differs")


def session(row):
    mode=row["mode"]
    active=mode in ("angles","combined")
    combined=mode=="combined"
    pre=row["estimate"]
    r=row["report"]
    need(r["version"]==pre["version"]==lab.VERSION and pre["format"]==3 and
         pre["angles"] is r["angles"] is active and pre["guards"] is r["guards"] is combined and
         r["trim"] is combined and r["extra_parsers"]==(2 if combined else 0)
         and r["jobs"]==2 and r["mode"]=="edit" and r["interactive"] and r["check"] and
         r["overlap"] and not r["keep"] and r["minimum"]==pre["minimum"]==3 and
         pre["rows"]==48 and pre["candidates"]==47 and pre["ninja"] and not pre["blocked"] and
         pos(r["close_ns"]) and r["close_ns"]<=row["close_ns"],"session flags")
    summarize(r,row["summary"])
    for i,(step,t) in enumerate(zip(r["steps"],row["steps"],strict=True)):
        need(0<=step["plan_ns"]<=step["ns"]<=t["ns"] and not step["status"] and
             step["reused_plan"]==bool(i) and step["launched"]==(1 if i else 48)
             and step["served"]==step["verified"] and
             all("check_ns" in e and e["object"] for e in step["events"] if e["result"]=="shared"),
             "missing checks")
        if i:
            need(step["served"]==1 and step["events"][0]["mode"]==("nested" if active else "single"),
                 "edit route")
        else:
            need(step["served"]==pre["shared"] and step["served"]==(29 if active else 0),
                 "plan and actual coverage")


def installed_run(d,first):
    exe=first["compiler"]["angle"]
    runtime={k:digest(data) for k,data in lab.contents().items()}
    runtime["cc1plus"]=exe["cc1plus"]
    need(d["format"]==1 and d["version"]==lab.VERSION and d["script"]==b.sha(Path(installed.__file__))
         and d["runtime"]==runtime and d["sources"]==first["sources"] and
         d["launcher"]==CLIENT and d["options"]==first["options"],"installed engine")
    # Different temporary root, so compare within the same root, including all debug paths.
    need(len(d["products"])==5 and [p["result"] for p in d["products"]]==installed.run.src.OBSERVED,
         "application output")
    for i,p in enumerate(d["products"]):
        need(p["objects"].keys()==first["products"][i]["objects"].keys(),"missing Qt objects")
        if i:
            installed.run.delta(d["products"][i-1],p,installed.run.src.KEYS[i-1])
    need([r["mode"] for r in d["runs"]]==["direct","normal","angles","combined"],"packaged variants")
    for row in d["runs"]:
        for t,p in zip(row["steps"],d["products"],strict=True):
            need(pos(t["ns"]) and t["products"]==edits.fingerprint(p),"different linked products")
        if row["mode"]!="direct":
            session(row)
    c=d["changes"]
    need(c["format"]==1 and c["plan"]==pool.probe.PLAN and c["script"]==b.sha(Path(pool.probe.__file__))
         and c["engine"]==exe and c["control"]==compiler(audit.REF) and c["launcher"]==CLIENT
         and c["program"]==b.sha(lab.NEXT/"launch/igcc-lab") and c["report"]["angles"] and
         c["report"]["guards"] and c["report"]["trim"] and c["report"]["extra_parsers"]==2,"reload inputs")
    summarize(c["report"],d["summary"])
    pool.check_rebuild(c,lab.VERSION)
    return runtime


def verify(folder=None,record=False):
    first=json.load(gzip.open(ANGLE/"first.json.gz"))
    validate(first,"first")
    raw=gzip.decompress((RESULTS/"installed.json.gz").read_bytes())
    need(not audit.PRIVATE.search(raw),"local paths")
    runtime=installed_run(json.loads(raw),first)
    index=RESULTS/"package.json"
    sums=assets(folder,runtime) if folder else json.loads(index.read_text())["assets"]
    need(set(sums)=={PACKAGE,SOURCE} and all(audit.sha(v) for v in sums.values()),"asset digests")
    info=dict(version=lab.VERSION,assets=sums,source=recipe(),installed=digest(raw),files=expect(runtime))
    if record:
        need(folder and not index.exists(),"require release folder and new identity")
        index.write_text(json.dumps(info,sort_keys=True,indent=2)+"\n")
    need(info==json.loads(index.read_text()),"release manifest")
    print("Verified lab6 CLI, declarations, linked program, edits and source manifest")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--folder",type=Path)
    p.add_argument("--record",action="store_true")
    opt=p.parse_args()
    verify(opt.folder,opt.record)
