#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check DWARF identity transfers without running the experimental compiler."""
import gzip
import json
import re
from pathlib import Path

from probe import HERE, OPTIONS, digest, need, prefixes
import image
import inject
import source_map as maps
import moc_utils as moc

RESULTS=HERE/"results"
LAB=json.loads((HERE.parents[1]/"editor/results/identity.json").read_text())
EMPTY=digest(b"")
COLD="ec3370f4891ef6fa80d235a198f49597e9c93318ba4cebb6ca6e54f707c8133f"
TRANSFORM="9c1e30c104fcf75db717afc320465c48531854d26c660eb861feb2deb2f2d528"
SOURCES=("build","inject.py","dwarf.mk","probe.py","../focus/focus.py","../focus/debug_modes.py",
         "../nested/trial.py","../watch/branch.py","../resume/driver.py")
PRIVATE=rb"/(?:home|Users|work|tmp|Volumes)/|ssh-ed25519|192\.168\.|Authorization:"


def sha(h):
    return isinstance(h,str) and re.fullmatch("[a-f0-9]{64}",h)


def positive(n):
    return type(n) is int and n>0


def machine(h):
    need(sha(h),"engine digest")
    return dict(cc1plus=h,target="x86_64-linux-gnu")


def read(name,where=RESULTS):
    raw=gzip.decompress((where/(name+".json.gz")).read_bytes())
    need(not re.search(PRIVATE,raw),"private path in report")
    return json.loads(raw)


def common(doc,engine):
    need(doc["format"]==1 and doc["compiler"]==machine(engine)
         and doc["reference"]==machine(LAB["reference"]),"unexpected experiment")


def success(v):
    need(set(v)=={"deps","obj","status","stderr"} and type(v["status"]) is int and not v["status"]
         and sha(v["deps"]) and sha(v["obj"]) and sha(v["stderr"]),"incomplete compile")


def refused(v,base=False):
    reason="cannot switch input or prefix used __BASE_FILE__" if base else "unsupported assembly or file state"
    message=digest(("igcc-resume: "+reason+"\n").encode())
    need(v==dict(deps=None,obj=None,status=125,stderr=message),"unexpected refusal")


def debug(table,version):
    need(table==sorted(set(table)) and {".debug_info",".debug_abbrev",".debug_line"}<=set(table)
         and all(re.fullmatch(r"\.debug_[a-z0-9_]+",k) for k in table)
         and (".debug_line_str" in table)==(version==5),"wrong debug sections")


# Recomputed from the complete pinned Creator archive with trial.group.
GROUPS={"cpp":"e3b676cbc0760c5c7d29a7bd1f3d57c1ada94ad2be0f772bb0d2fa113ce4268b",
        "utils":"e9abc232bab96bf50890350aaade443142db5368359c40ac437624fe616c5936"}


def compare_meta(name,meta,count):
    if name in GROUPS:
        need(digest(json.dumps(meta,sort_keys=True,separators=(",",":")).encode())==GROUPS[name],
             "different group of sources")
    known=read(name,HERE.parent/"nested/results")["meta"]
    def inputs(d):
        return {k:v for k,v in d.items() if k!="files"}
    partial=meta["files"]
    first=min(len(known["files"]),len(partial))
    need(inputs(meta)==inputs(known) and partial[:first]==known["files"][:first]
         and len(partial)==count==len({v["file"] for v in partial})
         and all(sha(f["source"]) and sha(f["header"]) and positive(f["cut"]) and
                 re.fullmatch(r"[a-zA-Z0-9_.-]+\.cpp",f["file"]) for f in partial),
         "different prefix, options or sources")


def probe_data(doc,engine,folder,count,modes):
    common(doc,engine)
    scripts=SOURCES
    if folder=="utils":
        scripts=moc.SCRIPTS
        need(scripts==(*SOURCES,"moc_utils.py") and
             doc["moc"]["tool"]==read("lua",HERE.parent/"siblings/results")["generated"]["moc"],
             "different Qt moc")
        records=doc["moc"]["files"]
        files={r["file"]:r for r in doc["runs"][0]["inputs"]["files"]}
        need(records.keys()==moc.INPUTS.keys(),"missing Qt include")
        for output,name in moc.INPUTS.items():
            record=records[output]
            src=files[Path(name).with_suffix(".cpp").name]
            need(record["source"]==src["source" if name.endswith(".cpp") else "header"]
                 and record["stderr"]==EMPTY and sha(record["generated"]) and record["generated"]!=EMPTY,
                 "different moc input or diagnostics")
    else:
        need("moc" not in doc,"unexpected Qt include")
    need(doc["scripts"]=={k:digest((HERE/k).read_bytes()) for k in scripts}
         and doc["archive"]==prefixes.ARCHIVE_SHA and [r["mode"] for r in doc["runs"]]==list(modes),
         "wrong compiler harness or modes")
    meta=doc["runs"][0]["inputs"]
    compare_meta(folder,meta,count)
    matched=denied=0
    for run in doc["runs"]:
        mode=run["mode"]
        rows=run["records"]
        need(mode in OPTIONS and run["group"]==folder and run["inputs"]==meta and
             [r["source"] for r in rows]==[f["file"] for f in meta["files"]],"source order")
        need(all(positive(r[k]) for r in rows for k in ("wall","reference_ns"))
             and positive(run["setup_ns"]) and positive(run["batch_ns"]) and positive(run["control_ns"])
             and run["setup_ns"]+sum(r["wall"] for r in rows)<=run["batch_ns"]
             and sum(r["reference_ns"] for r in rows)<=run["control_ns"],"group timing")
        for r in rows:
            success(r["reference"])
            if mode=="verbose":
                refused(r["candidate"])
                need(r["refused"] is True and "changed" not in r and "debug" not in r,"verbose")
                denied+=1
            else:
                need(r["candidate"]==r["reference"] and not r["changed"] and "refused" not in r,
                     "different object, depfile, diagnostics or status")
                if mode=="none":
                    need(r["debug"]==[],"unexpected debug records")
                else:
                    debug(r["debug"],4 if "-gdwarf-4" in OPTIONS[mode] else 5)
                matched+=1
    return matched,denied


def location(v,nested,flags,index,number):
    name=maps.NAMES[index]
    content,_,_,start=maps.body(name,nested,number)
    version=next((int(a[-1]) for a in reversed(flags) if a.startswith("-gdwarf-")),5)
    need(v["source"]==digest(content) and v["location"]==name+".cpp" and sha(v["binary"])
         and type(v["line"]) is int and start<=v["line"]<=start+5
         and v["version"]==version,"wrong file, PC, line or version")
    debug(v["debug"],version)
    success(v["control"])
    need(v["trial"]==v["control"] and v["trial"]["stderr"]==EMPTY,"different output")


def source_data(d,engine):
    common(d,engine)
    need(d["script"]==digest((HERE/"source_map.py").read_bytes()) and d["common"]==digest(maps.COMMON)
         and d["second"]==digest(maps.SECOND),"wrong executable test")
    expected=[(kind,list(flags)) for kind in (False,True) for flags in maps.CASES]
    need([(g["nested"],g["flags"]) for g in d["groups"]]==expected,"missing DWARF mode")
    passed=0
    for group in d["groups"]:
        nested=group["nested"]
        flags=group["flags"]
        rows=group["files"]
        edits=group["updates"]
        need(len(rows)==3 and len(edits)==(3 if nested else 0),"wrong switch count")
        for i,row in enumerate(rows):
            location(row,nested,flags,i,6+i)
        if nested:
            for row,n in zip(edits[:2],(19,3)):
                location(row,nested,flags,1,n)
            location(edits[-1],nested,flags,2,8)
            need(edits[-1]==rows[-1] and len({r["trial"]["obj"] for r in rows+edits})==5,
                 "wrong output after leaving edit mode")
        passed+=len(rows)+len(edits)
    need([(r["nested"],r["flags"],r["base"]) for r in d["refusals"]]==[
        (n,list(f),base) for n in (False,True) for f,base in maps.REFUSALS],"missing refusal")
    for r in d["refusals"]:
        refused(r["trial"],r["base"])
    return passed,len(d["refusals"])


def source(root):
    need(inject.PARSER==LAB["units"]["parser.cc"] and image.ENGINE==LAB["cc1plus"]
         and image.CLIENT==LAB["client"] and image.LAB3==LAB["assets"]["igcc-lab_0.5.1.lab3_amd64.deb"],
         "wrong lab3 inputs")
    if root is not None:
        data=(Path(root)/"parser.cc").read_bytes()
        need(digest(inject.generate(data))==TRANSFORM,"wrong generated parser")
