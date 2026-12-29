# SPDX-License-Identifier: GPL-3.0-or-later
"""Share only the prior workload and output checks. Verify the new runtime independently."""
import sys

from stage import HERE, NEXT, VERSION, hashes, need
from state_checks import transport
sys.path.insert(0,str(NEXT/"experiments/dwarf"))
import check_apps as previous
from check_trials import LAB, machine, positive, read
import builds

RESULTS=HERE/"results"
CONTROLS_DEBUG="3caf2b6de2e2759240bc1705ab4d6a17d0b78d425031c6fef3d0a02e82d617e2"
old=previous.editor


def image(engine):
    return dict(version="igcc-lab "+VERSION,compiler=machine(engine),client=LAB["client"],
                runtime={k:v for k,v in hashes().items() if k.endswith(".py")})


def inputs(doc,engine,project,profile,mode):
    need(doc["format"]==1 and doc["jobs"]==2 and doc["project"]==project and
         doc["profile"]==profile and doc["mode"]==mode and doc["scripts"]==builds.scripts()
         and doc["reference"]==machine(LAB["reference"]) and doc["image"]==image(engine),"runtime or inputs")
    order=[k for seq in builds.ORDERS[mode] for k in seq]
    need([r["side"] for r in doc["runs"]]==order,"trial order")
    if "plain" in order:
        need(doc["plain"]==machine(old.audit.PLAIN),"different GCC")
    else:
        need("plain" not in doc,"unexpected compiler")
    if "lab3" in order:
        need(doc["lab3"]==previous.runtime(engine,False),"lab3 compiler")
    else:
        need("lab3" not in doc,"unexpected previous version")
    sdk=project=="sdktool"
    ref=read(profile if sdk else "controls",old.RESULTS)
    expect=CONTROLS_DEBUG if not sdk and profile=="debug" else ref["options"]
    need(doc["options"]==expect and all(doc[k]==ref[k] for k in ("source","original","edits")),
         "options or revisions")
    return ref


def products(doc,ref):
    if doc["project"]=="sdktool":
        return previous.products(doc)
    sequence=doc["products"]
    need(len(sequence)==len(ref["products"])==9 and len({r["binary"] for r in sequence})==9,
         "incomplete QML application")
    for i,item in enumerate(sequence):
        old.audit.product(item,"controls")
        need(all(item[k]==ref["products"][i][k] for k in ("generated","probe")),"Qt code or probe")
        if i:
            edit=doc["edits"][i-1]
            need(builds.edits.product_change(sequence[i-1],item,edit["file"])==edit["changed"],
                 "unexpected QML change")
    return [builds.edits.fingerprint(r) for r in sequence]


def check_trial(doc,row,ids):
    sdk=doc["project"]=="sdktool"
    s=row["side"]
    records=row["steps"]
    need([r["products"] for r in records]==ids,"changed binaries, objects, dependencies or application")
    for i,item in enumerate(records):
        edges=item["ninja"]["edges"]
        ms=item["ninja"]["ms"]
        count=((1 if i else 25) if sdk else (2 if i else 70))
        need(positive(item["ns"]) and edges["compile"]==count and edges["link"]==1 and
             all(map(positive,edges.values())) and all(map(positive,ms.values())) and
             set(ms)<={"compile","archive","link","other","gap","overlap"} and
             0<sum(ms.values())*1000000<=item["ns"]+2000000,"incorrect build interval")
    builds.verify_report(row,doc["project"],doc["profile"])
    if s in ("plain","default"):
        need(row["close_ns"]==0,"direct compiler shutdown")
        return
    report=row["report"]
    need(report["format"]==1 and report["minimum"]==3 and
         0<report["close_ns"]<=row["close_ns"],"options or close")
    grouped=s!="lab3" or doc["profile"]=="lean"
    expected=(((7,23) if grouped else (23,23)) if sdk else ((2,65) if grouped else (1,1)))
    for i,step in enumerate(report["steps"]):
        need((step["groups"],step["candidates"])==expected,"selection or count")
        old.events(step,s=="checked",doc["products"][i],records[i]["ns"],i==0)
        for event in step["events"]:
            transport(event)


def check(doc,engine,project,profile,mode):
    ref=inputs(doc,engine,project,profile,mode)
    ids=products(doc,ref)
    for row in doc["runs"]:
        check_trial(doc,row,ids)
    if mode=="checked":
        count=sum(s["verified"] for s in doc["runs"][0]["report"]["steps"])
        need(count==(29 if project=="sdktool" else 72),"checked objects")
        print(project,profile,count,"verified")
    else:
        for key,n,clean,edits,total in old.summarize(doc):
            print(project,profile,key,n,"clean, edits, total",*(round(v,4) for v in (clean,edits,total)))
