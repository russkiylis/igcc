#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure a short edit session on Qt's tests through the packaged edit command and AUTOMOC."""
from argparse import ArgumentParser
import gzip
import json
import os
from pathlib import Path
import shutil
from statistics import median
from tempfile import TemporaryDirectory

import editor
from layout import VERSION
import qt_tasks as q
from timing_focus import CXX, LAUNCH, digest, edits, focus, qml, query, require

HERE = Path(__file__).resolve().parent
ORDERS = {"balanced":edits.ORDERS, "checked":[["checked"]], "pilot":[["live"]]}


def scripts():
    return {p.name:digest(p.read_bytes()) for p in
            (Path(__file__), Path(q.__file__), Path(edits.__file__), Path(focus.__file__))}


def totals(r):
    clean, *changed = [s["ns"] for s in r["steps"]]
    return clean, sum(changed), sum(changed[1:])/5, sum(changed)+clean+r["close_ns"]


def run(root, args):
    original = args.source.read_bytes()
    steps = list(q.revisions(original))
    src, folder = root/"src", root/"build"
    src.mkdir()
    path = src/q.SOURCE
    (src/"CMakeLists.txt").write_text(q.CMAKE)
    qml.ENV.update(QT_HASH_SEED="0", LC_ALL="C.UTF-8")
    tools = dict(default=CXX, live=CXX, checked=CXX)
    require(query(root, "igcc-lab", "--version").strip()=="igcc-lab "+VERSION, "wrong installed package")
    doc = dict(format=1, mode=args.mode, jobs=2, source=q.PIN, scripts=scripts(),
               edits=[dict(kind=k, sha=digest(data)) for k,data in steps],
               client=digest(LAUNCH.read_bytes()), engine=qml.compiler(focus.ENGINE/"cxx"),
               reference=qml.compiler(CXX), runs=[], products=[])
    if args.mode == "balanced":
        tools["plain"] = qml.baseline(root, args.plain)
        doc["plain"] = qml.compiler(tools["plain"])
    for order in ORDERS[args.mode]:
        for side in order:
            path.write_bytes(original)
            os.utime(path, (edits.EPOCH, edits.EPOCH))
            targets, opts = q.configure(src, folder, tools[side], side in ("live","checked"))
            require(doc.setdefault("options", opts)==opts,"changed options")
            trial = dict(side=side, steps=[], close_ns=0)
            log = folder/".ninja_log"
            snapshot = log.read_bytes() if log.exists() else b""
            previous = None
            cmd = ["igcc-lab","edit", folder]
            with edits.builder(root, folder, side, trial, interactive_command=cmd) as step:
                for i,(name,body) in enumerate([("clean",original),*steps]):
                    if i:
                        path.write_bytes(body)
                    elapsed = step()
                    after = log.read_bytes()
                    ninja = edits.intervals(edits.recent(snapshot,after),"tasks")
                    snapshot = after
                    require(ninja["edges"]["compile"]==(1 if i else 2)
                            and ninja["edges"].get("other",0)>0, "missing compile or moc")
                    product = q.outputs(folder,targets,i==len(steps))
                    if i:
                        q.delta(previous,product,i==len(steps))
                    previous = product
                    if not doc["runs"]:
                        doc["products"].append(product)
                    require(doc["products"][i]==product,("product changed",side,name))
                    trial["steps"].append(dict(ns=elapsed, products=edits.fingerprint(product), ninja=ninja))
            if side in ("live","checked"):
                for i,r in enumerate(trial["report"]["steps"]):
                    require(r["served"]==int(i>0) and r["reused"]==int(i>1)
                            and r["verified"]==int(i>0 and side=="checked"),
                            ("unexpected reuse",i,r["results"]))
            doc["runs"].append(trial)
            print(side,"clean/edits/later mean/total",*[round(v/1e9,4) for v in totals(trial)],flush=True)
            shutil.rmtree(folder)
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("source",type=Path)
    cli.add_argument("output",type=Path)
    cli.add_argument("--plain",type=Path)
    cli.add_argument("--mode",choices=ORDERS,default="pilot")
    opt=cli.parse_args()
    require(not opt.output.exists() and (opt.plain or opt.mode!="balanced"),"bad output or missing baseline")
    with TemporaryDirectory() as tmp:
        data=run(Path(tmp).resolve(),opt)
    with opt.output.open("xb") as out:
        out.write(gzip.compress((json.dumps(data,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
    for side in ORDERS[opt.mode][0]:
        rows=[totals(r) for r in data["runs"] if r["side"]==side]
        print(side,"median",*[round(median(x)/1e9,3) for x in zip(*rows)])
