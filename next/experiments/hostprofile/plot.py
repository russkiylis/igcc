#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plot sums of nine task medians with a shared zero baseline."""
from argparse import ArgumentParser
from html import escape
from pathlib import Path
from statistics import median
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import paired


def numbers():
    isa=paired.load("hostisa",False)
    tune=paired.load("hostprofile",False)
    paired.need(isa.keys()==tune.keys(),"workloads")
    def total(data,side):
        return sum(median(r[side]["wall"] for r in q) for q in data.values())/1e9
    return [(total(batch,a),total(batch,b)) for batch,a,b in (
        (isa,"generic","wide"),(tune,"generic_old","wide_old"),(tune,"generic_new","wide_new"))]


def chart(ru):
    sections=numbers()
    width=535/max(max(p) for p in sections)
    title="Сборка самого GCC для x86-64-v3" if ru else "Building GCC itself for x86-64-v3"
    subtitle=("9 задач Qt   ·   8 повторов   ·   сумма медиан, меньше лучше" if ru else
              "9 Qt tasks   ·   8 rounds   ·   sum of medians in seconds, lower is better")
    labels=(["До BOLT","Общий профиль BOLT","Отдельно обученные профили BOLT"] if ru else
            ["Before BOLT","Shared BOLT profile","Individually trained BOLT profiles"])
    def f(s):
        return s.replace(".",",") if ru else s
    parts=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 940 548" width="940" height="548" role="img" aria-labelledby="title desc">',
           f'<title id="title">{title}</title>',f'<desc id="desc">{subtitle}</desc>',
           '<rect width="940" height="548" rx="14" fill="#f6f8fb"/>',
           '<g font-family="system-ui, sans-serif" fill="#182538">']
    def text(x,y,value,size,weight=450,color="#182538",anchor="start"):
        parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" fill="{color}">{escape(value)}</text>')
    text(32,42,title,29,730)
    text(32,73,subtitle,17,450,"#48576c")
    for i,(a,b) in enumerate(sections):
        y=112+132*i
        text(32,y,labels[i],19,650)
        delta=b/a-1
        text(900,y,f(f"v3  {delta:+.2%}"),18,720,"#984517" if delta>=0 else "#116d50","end")
        for j,v in enumerate((a,b)):
            top=y+14+35*j
            color=("#335f9c","#08726a")[j]
            text(32,top+18,["x86-64","x86-64-v3"][j],16,540,color)
            parts.append(f'<rect x="170" y="{top}" width="{v*width:.2f}" height="23" rx="3" fill="{color}"/>')
            text(900,top+18,f(f"{v:.3f}")+(" с" if ru else " s"),17,600,anchor="end")
        parts.append(f'<path d="M32 {y+102}H905" stroke="#ced7e2"/>')
    msg=("Ryzen 5 3600  ·  GCC 16.2  ·  одинаковые флаги проекта  ·  без PCH и кеша объектов" if ru else
         "Ryzen 5 3600  ·  GCC 16.2  ·  same target flags  ·  no PCH or object reuse")
    text(32,517,msg,16,450,"#48576c")
    parts.append('</g></svg>')
    return "\n".join(parts)+"\n"


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--check",action="store_true")
    opt=cli.parse_args()
    for ru in (False,True):
        path=HERE/("host-ru.svg" if ru else "host-en.svg")
        if opt.check:
            paired.need(path.read_bytes()==chart(ru).encode(),"chart data")
        else:
            path.write_text(chart(ru))
    print(numbers())
