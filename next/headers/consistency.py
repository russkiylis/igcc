#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pair every lab5 run by work, round and step before aggregating the speedups."""
import argparse
from collections import Counter
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
LABELS={"plain":"GCC 16.2","default":"ig++ exp2","lab4":"lab4"}
SETS=(("QML","qml/results","release","extended",6,4,("plain","default")),
      ("C++","results","templates-balanced","trial",4,6,("plain","default","lab4")))


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def pair(runs,subject,rounds,edits,controls):
    n=len(controls)+1
    pool={subject,*controls}
    need(len(pool)==n and len(runs)==n*rounds and rounds>0 and edits>0,"incomplete sample")
    values={name:([],[],[]) for name in controls}
    positions=[Counter() for _ in pool]
    transitions=Counter()
    for i in range(0,len(runs),n):
        row=runs[i:i+n]
        sides=[r["side"] for r in row]
        need(set(sides)==pool,"missing compiler from round")
        for j,label in enumerate(sides):
            positions[j][label]+=1
        transitions.update(zip(sides,sides[1:]))
        clocks={r["side"]:[s["wall"] for s in r["steps"]] for r in row}
        need(all(len(seq)==edits+1 and all(type(k) is int and k>0 for k in seq)
                 for seq in clocks.values()),"missing or invalid step")
        lab=clocks[subject]
        for name,(clean,series,each) in values.items():
            ref=clocks[name]
            clean.append(Fraction(ref[0],lab[0]))
            series.append(Fraction(sum(ref[1:]),sum(lab[1:])))
            each.extend(Fraction(a,b) for a,b in zip(ref[1:],lab[1:],strict=True))
    expected={key:rounds//n for key in pool}
    need(all(count==expected for count in positions),"unbalanced order")
    need(transitions=={(a,b):rounds//n for a in pool for b in pool if a!=b},"transitions")
    return values


def report(ru=False):
    def number(x):
        v=f"{float(x):.3f}"
        return v.replace(".",",") if ru else v
    def span(xs):
        return f"{number(min(xs))}–{number(max(xs))}×"
    def wins(xs):
        return f"{sum(x>1 for x in xs)}/{len(xs)}"
    lines=[("| Задача | С чем сравнили | С нуля | Все правки за круг | Отдельная правка | Выиграно правок |"
            if ru else "| Case | Compared with | Clean | Edits per round | One edit | Edit wins |"),
           "|---|---|---:|---:|---:|---:|"]
    for kind,folder,key,subject,rounds,edits,controls in SETS:
        root=HERE/folder
        raw=gzip.decompress((root/(key+".json.gz")).read_bytes())
        identity=json.loads((root/"identity.json").read_bytes())["reports"][key]
        need(sha256(raw).hexdigest()==identity,"timing report changed")
        values=pair(json.loads(raw)["runs"],subject,rounds,edits,controls)
        for name,(clean,series,each) in values.items():
            need(min(clean)>1 and min(series)>1,"clean or edit-series loss")
            lines.append("| "+" | ".join((kind,LABELS[name],span(clean),span(series),span(each),wins(each)))+" |")
    return "\n".join(lines)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check",action="store_true")
    args=cli.parse_args()
    for language in (False,True):
        table=report(language)
        print(table)
        if args.check:
            need((HERE/"RESULTS.md").read_text().count(table)==1,"refresh RESULTS.md")
