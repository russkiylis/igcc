#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay lab6 over the full Qt 6.8.2 database. Command eligibility cannot predict wall time."""
from argparse import ArgumentParser
from collections import Counter
from heapq import heappop,heappush
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"headers"))
import coverage_qt as c
from coverage_qt import need,digest
import assemble_lab as lab

RESULT=HERE/"results/qt-plans.json"
SCRIPT=HERE/"sample_plan.py"
MODES={f"{key}-{n}":(n,g,a) for n in (3,2) for key,g,a in (
        ("default",False,False),("angles",False,True),("guards",True,False),("both",True,True))}
READY="LNGQ"


def collect(git,rows):
    old=json.loads(c.old.RECORD.read_bytes())["categories"]
    with TemporaryDirectory() as tmp:
        root=Path(tmp).resolve()
        (root/"lib").mkdir()
        lab.stage(root/"lib/igcc-lab",root/"bin")
        cmd=root/"bin/igcc-lab-plan"
        base,_=c.stage(root,git,rows,old)
        db=base/"compile_commands.json"
        before=digest(db)
        data={}
        for k,(n,g,a) in MODES.items():
            p=subprocess.run([sys.executable,"-IB",SCRIPT,cmd,base,str(n),str(int(g)),str(int(a))],
                             env={"LC_ALL":"C","IGCC_CACHE":"0","IGCC_PIPE":"0"},
                             cwd=root,capture_output=True,timeout=240)
            if p.returncode or p.stderr:
                raise ValueError(p.stderr[-920:])
            need(not any(w in p.stdout for w in (b".cpp",b"/",b".o",b"-O0")),"unexpected text")
            need(before==digest(db) and list(base.iterdir())==[db],"database or output changed")
            row=data[k]=json.loads(p.stdout)
            print(k,row["command"]["shared"],flush=True)
        return data


def starts(intervals):
    """Count parsers for fixed jobs, each available only after one job ends.

    Keep every parser for this group until the end. An idle one handles any
    later member. Earliest end first gives the minimum required parser count
    under these assumptions. The intervals came from ordinary ig++, not lab6.
    """
    active=[]
    for start,end in sorted(intervals):
        need(type(start) is type(end) is int and 0<=start<end,"empty or invalid interval")
        if active and active[0]<=start:
            heappop(active)
        heappush(active,end)
    return len(active)


def occupancy(groups,rows,clock):
    initial=two=overlap=0
    for g in groups:
        count=starts(clock[rows[i]["output"]] for i in g)
        initial+=count
        if len(g)==2:
            two+=1
            overlap+=count==2
    return dict(starts=initial,reuses=sum(map(len,groups))-initial,pairs=two,overlap=overlap)


def summarize(case,profile,rows,times):
    limit,guards,angles=MODES[case]
    text=profile["labels"]
    groups=profile["groups"]
    info=profile["command"]
    need(len(text)==len(rows) and set(text)<=set(c.CATEGORIES),"labels")
    members=sorted(i for group in groups for i in group)
    need(members==[i for i,name in enumerate(text) if name in READY],"missing or overlapping members")
    need(groups==sorted(groups) and all(len(g)>=limit and g==sorted(g) and
         len({text[i] for i in g})==1 for g in groups),"group membership")
    need(all(c.kind(rows[i]["file"])==("qml-cache" if text[i]=="Q" else "source")
             for i in members),"file type")
    ct=Counter(text)
    need(info["format"]==3 and info["version"]==lab.VERSION and info["minimum"]==limit
         and info["guards"] is guards and info["angles"] is angles and info["simulate"] is True
         and info["blocked"]==[] and 0<info["changed"]<=len(rows) and info["keep"]=="none"
         and info["rows"]==len(rows) and info["candidates"]==len(rows)-ct["."],"options")
    need(info["groups"]==len(groups) and info["shared"]==len(members)
         and info["guarded"]==ct["G"] and info["single_prefix"]==ct["S"]
         and sum(info["skipped"].values())==ct["."]+ct["X"] and
         info["modes"]==dict(literal=ct["L"],qml=ct["Q"],nested=ct["G"]+ct["N"],single=ct["S"]+ct["X"]),
         "command output")
    def ms(ids):
        return c.cost(ids,rows,times)["ms"]["igcc"]
    total=ms(range(len(rows)))
    return dict(groups=len(groups),members=len(members),individual=ct["S"],other=ct["."]+ct["X"],
                previous_ms=ms(members),all_ms=total,share=round(100*ms(members)/total,3),
                intervals=occupancy(groups,rows,times['igcc']))


def report(git=None):
    rows,times,ids=c.inputs()
    need(len(rows)==8691,"full database")
    data=collect(git,rows) if git else json.loads(RESULT.read_bytes())["plans"]
    need(set(data)==set(MODES),"profiles")
    prior=json.loads(c.RECORD.read_bytes())["profiles"]
    totals={k:summarize(k,row,rows,times) for k,row in data.items()}
    for k in ("default","guards"):
        item=data[k+"-3"]
        need({j:item[j] for j in ("labels","groups")}==prior[k],"different control")
    for threshold in (2,3):
        for ordinary,extended in (("default","angles"),("guards","both")):
            lo,hi=[data[f"{key}-{threshold}"] for key in (ordinary,extended)]
            need(all(lo[name]==hi[name] for name in ("labels","groups")),"new angle groups")
    for k in ("default","guards"):
        lo,hi=[data[k+"-"+str(n)] for n in (2,3)]
        need([g for g in lo["groups"] if len(g)>2]==hi["groups"],"displaced groups")
        before,after=[totals[k+"-"+str(n)]["intervals"] for n in (3,2)]
        need(after["reuses"]-before["reuses"]==after["pairs"]-after["overlap"],"non-pair change")
    assets=json.loads((HERE/"results/package.json").read_bytes())["files"]
    need(assets["usr/bin/igcc-lab-plan"]==lab.angle.digest(lab.preflight())
         and all(assets["usr/lib/igcc-lab/"+k]==lab.angle.digest(v) for k,v in lab.contents().items()),
         "release runtime")
    return dict(format=1,inputs=ids,source=c.survey.SOURCE,reference=digest(c.RECORD),
                scripts={p.name:digest(p) for p in (Path(__file__),SCRIPT,Path(c.__file__))},
                runtime={k:lab.angle.digest(v) for k,v in lab.contents().items()},
                command=lab.angle.digest(lab.preflight()),plans=data,summary=totals)


def run(git,write):
    if write:
        need(git and not RESULT.exists(),"use new output and local sources")
    data=report(git)
    if write:
        with RESULT.open("x") as out:
            out.write(json.dumps(data,sort_keys=True,separators=(",",":"))+"\n")
    need(data==json.loads(RESULT.read_bytes()),"stale report")
    for key in MODES:
        row=data["summary"][key]
        print(key,row["groups"],"groups,",row["members"],"candidates,",
              row["share"],"% of previous task time,",row["individual"],"individuals,",row["intervals"])


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--git",type=Path)
    p.add_argument("--record",action="store_true")
    opt=p.parse_args()
    run(opt.git,opt.record)
