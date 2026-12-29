#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the lab4 release evidence without building or installing either compiler."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import sys

import app_checks as apps
from app_checks import RESULTS, old, read
from stage import HERE, NEXT, VERSION, need
import deb_files
from deb_files import digest, file_sha
import extra_checks as extra
import faults
import fallbacks
import state_checks as state
from state_checks import sha
import record_rebuild

sys.path.insert(0,str(NEXT/"tools"))
import session_report

LANGUAGES={"clock","dialects","edit-dialects"}
SAFETY={"faults","smoke","switches","demo","fallbacks"}
TASKS={"tasks","tasks-check"}
PROFILES={
    "sdktool-debug":{"pilot","checked","dual","balanced"},
    "sdktool-lean":{"checked","dual","balanced"},
    "controls-debug":{"pilot","checked","balanced"},
    "controls-lean":{"checked","quick"},
}
APPS={key+"-"+mode for key,modes in PROFILES.items() for mode in modes}
RECORDS={"rebuild"}|LANGUAGES|SAFETY|APPS|TASKS
PUBLIC=deb_files.PUBLIC
MANIFEST="726c2351262d15f4c27d66662dd4d6e03188eb1f00580acfff92f764a1856011"
TEXT="b75f1a985227a1fbbd89f2bc85c3740a7204a27f9b6a70affe2dcbf1ca66182a"


def identity(meta):
    base=apps.LAB
    ref=json.loads((NEXT/"experiments/dwarf/results/identity.json").read_text())
    need(meta["format"]==1 and meta["version"]==VERSION and meta["cc1plus"]==ref["cc1plus"]
         and meta["before_bolt"]==ref["before"] and
         meta["units"]=={**base["units"],"parser.cc":ref["parser"]} and
         all(meta[k]==base[k] for k in ("reference","client","editor_fdata","fdata","profdata")),
         "compiler lineage")
    files={str(p.relative_to(HERE)):file_sha(p) for directory in (HERE,HERE/"runtime")
           for p in directory.iterdir() if p.is_file() and p.suffix in ("",".py",".mk")}
    need(meta["inputs"]==files and meta["readme"]==file_sha(HERE/"README.md"),"changed file or runner")
    need(set(meta["assets"])=={PUBLIC+".deb",PUBLIC+"_source.tar.xz"} and
         all(sha(v) for v in meta["assets"].values()),"source or package digest")
    need(set(meta["reports"])==RECORDS=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"report list")


def load(name,info):
    path=RESULTS/(name+".json.gz")
    raw=gzip.decompress(path.read_bytes())
    need(digest(raw)==info["reports"][name] and b"invalid-candidate" not in raw and
         b"test-edit-error" not in raw,"report privacy or digest")
    d=read(name,RESULTS)
    need(d["format"]==1,"changed format")
    return d


def sessions(d):
    if isinstance(d,dict):
        if all(k in d for k in ("format","version","steps","check")):
            yield d
        else:
            for item in d.values():
                yield from sessions(item)
    elif isinstance(d,list):
        for item in d:
            yield from sessions(item)


def privacy(data):
    n=0
    for doc in sessions(data):
        total,_=session_report.summarize(doc)
        need(total["closed"],"unfinished recording")
        n+=1
    print(n,"complete reports read by the standalone summary utility")


def safety(data,info):
    compiler,client=info["cc1plus"],info["client"]
    state.basic(data["smoke"],compiler,client)
    state.nested(data["switches"],compiler,client)
    old.audit.demo(data["demo"],compiler,version=VERSION)
    faults.validate(data["faults"],compiler,client)
    fallbacks.check(data["fallbacks"])
    need(data["fallbacks"]["client"]==client,"wrong fallback launcher")


def rebuild(d,info):
    first,other=d["original"],d["rebuilt"]
    need(d["format"]==1 and d["source"]==info["assets"][PUBLIC+"_source.tar.xz"]
         and d["manifest"]==MANIFEST and d["inputs"]==116 and
         d["script"]==file_sha(HERE/"record_rebuild.py") and d["helper"]==file_sha(NEXT/"editor/rebuilt.py")
         and first["deb"]==info["assets"][PUBLIC+".deb"] and first["text"]==TEXT
         and first["cc1plus"]==info["cc1plus"] and first["client"]==other["client"]==info["client"]
         and first["files"]==other["files"]==25 and d["units"]==info["units"] and len(d["units"])==7
         and d["profile"]==info["editor_fdata"] and d["profdata"]==info["profdata"]
         and all(sha(other[k]) for k in ("cc1plus","deb","text")) and
         sha(d["before_hooks"]) and sha(d["before_bolt"]),"independent rebuild inputs")
    same=first["cc1plus"]==other["cc1plus"]
    expect=[] if same else [deb_files.LIB+"cc1plus",deb_files.DOC+"build-info"]
    need(d["changed"]==expect and (same or first["deb"]!=other["deb"]) and
         (not same or first["text"]==other["text"]),"unexpected rebuild changes")
    rebuilt={**other,"reference":info["reference"]}
    safety(d,rebuilt)
    extra.dialects(d,rebuilt)
    print("verified rebuilt package. Identical compiler",same,"text",first["text"]==other["text"],
          "package",first["deb"]==other["deb"])


def projects(data,info):
    for key in sorted(APPS):
        apps.check(data[key],info["cc1plus"],*key.split("-"))
    for key,modes in PROFILES.items():
        docs=[data[key+"-"+k] for k in modes]
        for section in ("source","original","edits","options","image","reference","scripts"):
            need(all(doc[section]==docs[0][section] for doc in docs),"changed comparison inputs")
        # Working paths vary between invocations. Within an invocation each
        # compiler must match exactly, including DWARF and linker output.
    count=extra.tasks(data["tasks"],info,False)+extra.tasks(data["tasks-check"],info,True)
    need(count==920,"QtTest pass count")
    print(count,"QtTest passes across all runs")


def verify(assets=None):
    info=json.loads((RESULTS/"identity.json").read_text())
    identity(info)
    data={key:load(key,info) for key in RECORDS}
    privacy(data)
    safety(data,info)
    extra.dialects(data,info)
    projects(data,info)
    rebuild(data["rebuild"],info)
    if assets:
        deb_files.verify_assets(assets.resolve())


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--assets",type=Path)
    verify(cli.parse_args().assets)
