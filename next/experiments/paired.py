#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Show how the measured compiler effect depends on the workload mix."""
from argparse import ArgumentParser
from collections import Counter
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

ROOT=Path(__file__).resolve().parent
BASE={"lexer","main","messagemanager","tasks"}
ALL=BASE|{"addkitoperation","findkeyoperation","getoperation","rmdeviceoperation","main-debug"}
WITHIN={
    "generic":("constants","leaves","types"),
    "declarator":("pointer","defer","both"),
    "postfix":("atoms","delimiters","names"),
    "overloads":("late","skip","compact"),
    "walk":("bind","trim","three"),
    "rescan":("late","split","empty"),
}
IMAGES={"foldbank":("leaves","wide","packed"),
        "direct":("previous","pair","stack"),
        "hostisa":("generic","wide","generic_bolt","wide_bolt"),
        "hostprofile":("generic_old","wide_old","generic_new","wide_new")}


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def checks(rows,size):
    order=rows[0]["order"]
    choices=set(order)
    need(len(rows)==size and size%4==0 and len(choices)==len(order)==4,"incomplete rotations")
    places=[Counter() for _ in choices]
    edges=Counter()
    for row in rows:
        seq=row["order"]
        need(set(row)==choices|{"order"} and len(seq)==4 and set(seq)==choices,"trial membership")
        for j,k in enumerate(seq):
            places[j][k]+=1
            for metric in ("wall","cpu"):
                t=row[k][metric]
                need(type(t) is int and t>0,"invalid time")
        edges.update(zip(seq,seq[1:]))
    need(all(p=={k:size//4 for k in choices} for p in places)
         and edges=={(a,b):size//4 for a in choices for b in choices if a!=b},"order bias")
    return choices


def load(study,optimized):
    folder=ROOT/study/"results"
    meta=json.loads((folder/"identity.json").read_bytes())
    names=(("optimized",) if optimized else
           ("basic","more") if study in WITHIN else ("screen","holdout"))
    count=4 if optimized else 8
    collection={}
    shared=None
    for key in names:
        raw=gzip.decompress((folder/(key+".json.gz")).read_bytes())
        need(sha256(raw).hexdigest()==meta["reports"][key],"changed timing data")
        d=json.loads(raw)
        need(d["jobs"]==1 and d["rounds"]==count and d["format"]==1,"conditions")
        for name,c in d["cases"].items():
            times=c["times"]
            sides=checks(times,count)
            products=c["products"]
            need(sides<=set(products) and all(v==next(iter(products.values())) for v in products.values()),
                 "different compiler outputs")
            sig=(sides,d["compiler"],d["archive"],d["qt"])
            if shared is None:
                shared=sig
            need(sig==shared and name not in collection,"mixed builds or duplicate input")
            collection[name]=times
    need(set(collection)==(BASE if optimized else ALL),"workload coverage")
    return collection


def compare(cases,base,trial):
    # Pair the same input and round. Separately ask how the sum of the
    # per-input medians changes. Both estimators ignore warm-up invocations.
    ratios={metric:[] for metric in ("wall","cpu")}
    weights=[]
    for rows in cases.values():
        for metric,values in ratios.items():
            values.extend(Fraction(r[trial][metric],r[base][metric]) for r in rows)
        weights.append(tuple(median([Fraction(r[k]["wall"]) for r in rows]) for k in (base,trial)))
    control,total=map(sum,zip(*weights))
    reduced=[(total-t)/(control-b) for b,t in weights]
    return dict(paired=median(ratios["wall"]),cpu=median(ratios["cpu"]),
                wins=sum(t<1 for t in ratios["wall"]),pairs=len(ratios["wall"]),
                files=sum(t<b for b,t in weights),jobs=len(weights),combined=total/control,
                low=min(reduced),high=max(reduced))


def pairs(name):
    if name in WITHIN:
        return [("normal",s) for s in WITHIN[name]]
    if name=="hostisa":
        return [("generic","wide"),("generic_bolt","wide_bolt")]
    if name=="hostprofile":
        return [("generic_old","wide_old"),("generic_new","wide_new"),
                ("generic_old","generic_new"),("wide_old","wide_new")]
    base,*variants=IMAGES[name]
    return [("exp2",base),*((base,s) for s in variants),*(("exp2",s) for s in variants)]


def pct(x,ru):
    s=f"{float(x)-1:+.2%}"
    return s.replace(".",",") if ru else s


def table(names,ru=False):
    lines=[("| Опыт | Вариант / база | Пары | CPU | Сумма | Без одного входа | Выиграно пар | Выиграно задач |"
            if ru else "| Study | Trial / base | Paired | CPU | Sum | Omit one input | Pair wins | Task wins |"),
           "|---|---|---:|---:|---:|---:|---:|---:|"]
    for name in names:
        for opt in ((False,True) if name in IMAGES else (False,)):
            c=load(name,opt)
            for base,trial in pairs(name):
                result=compare(c,base,trial)
                def v(key):
                    return pct(result[key],ru)
                label=f"[{name}]({name}/)"+(" -O2" if opt else "")
                fields=[label,trial+" / "+base,v("paired"),v("cpu"),v("combined"),
                        v("low")+" … "+v("high"),f'{result["wins"]}/{result["pairs"]}',
                        f'{result["files"]}/{result["jobs"]}']
                lines.append("| "+" | ".join(fields)+" |")
    return "\n".join(lines)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("names",nargs="*",help="experiment names")
    cli.add_argument("--check",action="store_true",help="check both tables in the experiment notes")
    cli.add_argument("--lang",choices=["en","ru"],default="en")
    o=cli.parse_args()
    names=o.names or [k for k in (*WITHIN,*IMAGES)
                      if (ROOT/k/"results/identity.json").is_file()]
    need(names,"no paired reports found")
    need(all(n in WITHIN or n in IMAGES for n in names),"unknown study")
    if o.check:
        for name in names:
            readme=(ROOT/name/"README.md").read_text()
            for language in (False,True):
                fragment=table([name],language).replace(f"[{name}]({name}/)",f"`{name}`")
                need(readme.count(fragment)==1,"stale paired table in "+name)
        print(len(names),"paired reports verified in two languages")
    else:
        print(table(names,o.lang=="ru"))
