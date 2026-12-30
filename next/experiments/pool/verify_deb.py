#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Inspect the Debian and source archives without installing anything. Replay the reload checks."""
from argparse import ArgumentParser
import gzip
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tarfile

import reload as probe
from verify_pool import LAB, CLIENT, HERE, audit, compiler, digest, require, sha
sys.path.insert(0,str(HERE.parents[1]/"debug"))
from deb_files import ar, members, file_sha

NAME = "igcc-lab-pool"
STEM = NAME+"_0.5.1.pool1_amd64"
DOC = "usr/share/doc/"+NAME+"/"
RESULTS = HERE/"deb/results"
SOURCE = {"pool.py":HERE/"pool.py","USAGE.md":HERE/"USAGE.md","package":HERE/"package",
          "COPYING":HERE.parents[2]/"COPYING"}


def inspect(folder):
    hashes = {}
    deb = folder/(STEM+".deb")
    src = folder/(STEM+"_source.tar.xz")
    for path in (deb,src):
        hashes[path.name] = h = file_sha(path)
        require(Path(str(path)+".sha256").read_text()==h+"  "+path.name+"\n","download checksums")
    require(subprocess.check_output(["ar","t",deb]).decode().splitlines()==
            ["debian-binary","control.tar.xz","data.tar.xz"] and ar(deb,"debian-binary")==b"2.0\n",
            "wrong Debian archive")
    with tarfile.open(fileobj=BytesIO(ar(deb,"control.tar.xz")),mode="r:xz") as f:
        control = {str(p):raw for p,_,raw in members(f)}
    require(set(control)=={"control"},"unexpected maintainer files")
    fields = control["control"].decode().splitlines()
    for name in ("Package: "+NAME,"Version: 0.5.1~pool1","Architecture: amd64",
                 "Depends: igcc-lab (= 0.5.1~lab5), python3 (>= 3.11)"):
        require(fields.count(name)==1,"package metadata")
    with tarfile.open(fileobj=BytesIO(ar(deb,"data.tar.xz")),mode="r:xz") as f:
        files = {str(p):(mode,raw) for p,mode,raw in members(f)}
    require(set(files)=={"usr/bin/"+NAME,DOC+"COPYING",DOC+"USAGE.md",DOC+"copyright"}
            and files["usr/bin/"+NAME]==(0o755,SOURCE["pool.py"].read_bytes())
            and all(files[DOC+k]==(0o644,SOURCE[k].read_bytes()) for k in ("COPYING","USAGE.md"))
            and files[DOC+"copyright"][0]==0o644 and b"GPL-3.0-or-later" in files[DOC+"copyright"][1],
            "package contents")
    with tarfile.open(src,"r:xz") as f:
        actual = {str(p):(mode,raw) for p,mode,raw in members(f)}
    require(actual=={NAME+"/"+key:(0o644,p.read_bytes()) for key,p in SOURCE.items()},"source archive")
    return hashes


def recovery(d):
    require(d["format"]==1 and d["plan"]==probe.PLAN and d["script"]==file_sha(Path(probe.__file__))
            and d["engine"]==compiler(LAB["cc1plus"]) and d["control"]==compiler(audit.REF)
            and d["launcher"]==CLIENT and d["program"]==file_sha(HERE/"pool.py"),"reload inputs")
    check_rebuild(d,LAB["version"])


def check_rebuild(d,version):
    report = d["report"]
    steps = report["steps"]
    require(report["jobs"]==2 and report["check"] and report["overlap"] and report["interactive"]
            and report["mode"]=="edit" and report["version"]==version
            and 0<report["close_ns"]<=d["close_ns"] and len(steps)==len(d["steps"])==len(probe.PLAN),
            "reload settings")
    prior = {}
    for i,(task,t,s) in enumerate(zip(probe.PLAN,d["steps"],steps,strict=True)):
        n = 4 if task in ("start","all") else 1
        require(t["value"]==probe.EXPECTED[i] and set(t["objects"])==set(probe.KEYS)
                and 0<s["ns"]<=t["ns"] and s["status"]==0 and s["candidates"]==s["groups"]==4
                and s["launched"]==n==s["served"]+s["direct"] and s["verified"]==s["served"]
                and s["reused_plan"]==(task not in ("start","db")) and not s["results"].get("mismatch"),
                "incomplete rebuild")
        objects = t["objects"]
        for k,e in objects.items():
            require(sha(e["obj"]) and sha(e["deps"]) and e["warn"]==(task=="warning" and k=="a")
                    and (not i or e["deps"]==prior[k]["deps"]),"dependency or warning")
        affected = set(probe.KEYS if n==4 else task if task in probe.KEYS else "a")
        require({k for k,v in objects.items() if not i or v["obj"]!=prior[k]["obj"]}==affected,
                "stale object")
        prior = objects
    require({s["events"][0]["slot"] for s in steps[1:5]}=={0,1,3,4} and steps[5]["reused"]==1
            and steps[6]["results"]=={"changed search":4} and steps[11]["results"]=={"diagnostic":1}
            and steps[12]["results"]=={"shared":1} and steps[13]["reused"]==0,
            "expected four owners, reuse and reload")
    print("4 slots, 15 linked results and 60 fresh object comparisons")


def verify(folder=None,record=False):
    raw = gzip.decompress((RESULTS/"reload.json.gz").read_bytes())
    require(not audit.PRIVATE.search(raw),"local details in report")
    recovery(json.loads(raw))
    files = {k:file_sha(p) for k,p in SOURCE.items()}
    index = RESULTS/"identity.json"
    if record:
        require(folder and not index.exists(),"provide new artifacts")
        data = dict(inputs=files,reload=digest(raw),archives=inspect(folder))
        index.write_text(json.dumps(data,sort_keys=True,indent=2)+"\n")
    doc = json.loads(index.read_bytes())
    require(doc["inputs"]==files and doc["reload"]==digest(raw)
            and set(doc["archives"])=={STEM+".deb",STEM+"_source.tar.xz"}
            and all(map(sha,doc["archives"].values())),"identity")
    if folder:
        require(inspect(folder)==doc["archives"],"different package")
        print("Debian and source contents agree with the checkout")


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--folder",type=Path)
    cli.add_argument("--record",action="store_true")
    o = cli.parse_args()
    verify(o.folder,o.record)
