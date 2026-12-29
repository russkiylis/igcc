# SPDX-License-Identifier: GPL-3.0-or-later
"""Recreate the two package identities and inspect each Qt Creator build and edit."""
import sys
from statistics import median

from check_trials import HERE, LAB, digest, image, machine, need, positive, read, sha

sys.path[:0]=[str(HERE.parents[1]/name) for name in ("editor","launch")]
import verify_editor as editor
import session_bench as bench


def runtime(engine,alternate):
    files=editor.runtime()
    if alternate:
        for name in image.BASE:
            data=editor.session().encode() if name=="session.py" else (
                editor.artifacts.FILES[editor.artifacts.LIB+name]).read_bytes()
            files[name]=digest(image.transform(name,data))
    ver=image.VERSION if alternate else LAB["version"]
    return dict(version="igcc-lab "+ver,compiler=machine(engine if alternate else LAB["cc1plus"]),
                client=LAB["client"],runtime=files)


def inputs(doc,engine,mode,profile):
    need(doc["format"]==1 and doc["jobs"]==2 and doc["mode"]==mode and doc["profile"]==profile
         and doc["flags"]==bench.FLAGS[profile] and doc["scripts"]==bench.scripts()
         and doc["reference"]==machine(LAB["reference"]) and doc["exp"]==runtime(engine,True)
         and doc["lab3"]==runtime(engine,False),"app experiment")
    if mode=="balanced":
        need(doc.get("plain")==machine(editor.audit.PLAIN),"wrong GCC control")
    else:
        need("plain" not in doc,"unexpected control")
    ref=read("lean" if profile=="none" else "debug",editor.RESULTS)
    need(all(doc[k]==ref[k] for k in ("source","edits","original"))
         and sha(doc["options"]) and (profile not in ("none","default") or doc["options"]==ref["options"]),
         "different app or flags")
    sequence=[side for group in bench.ORDERS[mode] for side in group]
    need(sequence==[r["side"] for r in doc["runs"]],"session order")


def products(doc):
    apps=doc["products"]
    need(len(apps)==len(doc["edits"])+1==13 and len({v["binary"] for v in apps})==13,
         "wrong executable count")
    target=editor.reference("debug-timing")["target"]
    for i,app in enumerate(apps):
        editor.audit.product(app,"sdktool")
        need(len(app["objects"])==25,"missing object")
        if i and bench.fname(i)==bench.MAIN:
            bench.f.verify_change(apps[i-1],app,target)
        elif i:
            bench.edits.product_change(apps[i-1],app,bench.LIBRARY)
    return [bench.edits.fingerprint(app) for app in apps]


def steps(doc,trial,hashes,coverage=bench.coverage):
    rows=trial["steps"]
    side=trial["side"]
    need([row["products"] for row in rows]==hashes,"product mismatch")
    for i,row in enumerate(rows):
        n=row["ninja"]
        edges,ms=n["edges"],n["ms"]
        need(positive(row["ns"]) and edges["compile"]==(1 if i else 25) and edges["link"]==1
             and all(map(positive,edges.values())) and all(map(positive,ms.values()))
             and set(ms)<={"compile","link","archive","other","gap","overlap"}
             and 0<sum(ms.values())*1000000<=row["ns"]+2000000,"unexpected clock or Ninja edges")
    if side in ("default","plain"):
        need(trial["close_ns"]==0 and "report" not in trial,"ordinary compiler report")
        return
    coverage(trial,doc["profile"])
    report=trial["report"]
    need(report["format"]==1 and report["minimum"]==3 and 0<report["close_ns"]<=trial["close_ns"],
         "session close or options")
    grouped=doc["profile"]=="none" or side!="lab3" and doc["profile"]!="verbose"
    for i,s in enumerate(report["steps"]):
        need((s["groups"],s["candidates"])==((7,23) if grouped else (23,23)),"unexpected groups")
        editor.events(s,side=="checked",doc["products"][i],rows[i]["ns"],i==0)


def verify(doc,engine,mode,profile):
    inputs(doc,engine,mode,profile)
    hashes=products(doc)
    for trial in doc["runs"]:
        steps(doc,trial,hashes)
    if mode=="checked":
        n=sum(v["verified"] for v in doc["runs"][0]["report"]["steps"])
        print(profile,n,"verified invocations")
        return
    for side in bench.ORDERS[mode][0]:
        totals=[bench.totals(t) for t in doc["runs"] if t["side"]==side]
        print(profile,side,len(totals),"clean, edits, complete (seconds)",
              *(round(median(samples)/1e9,4) for samples in zip(*totals)))
