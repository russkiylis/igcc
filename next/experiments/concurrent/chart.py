#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the two charts only from guarded, checked, complete rotations."""
from argparse import ArgumentParser
from contextlib import redirect_stdout
from html import escape
from io import StringIO
from statistics import median
from xml.etree import ElementTree

from verify_pair import RESULTS,SIDES,parent,read,require,validate


def chart(report,ru):
    def lang(en,russian):
        return russian if ru else en

    def fmt(n,digits=2):
        return f"{n:.{digits}f}".replace(".",lang(".",","))

    def sec(n):
        return fmt(n)+lang(" s"," с")

    ink="#eff8fd"
    gray="#bdd2df"
    water="#84cfff"
    sand="#ffcb87"
    green="#71efbc"
    muted="#284957"
    width,height=1032,500
    title=lang("Two changes in one Qt Creator source","Две правки в одном файле Qt Creator")
    note=lang("Time to rebuild settings.cpp, including the assembler. Shorter is faster.",
              "Пересборка settings.cpp до объектного файла с ассемблером. Короче — быстрее.")
    doc=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
         f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title description">',
         '<title id="title">'+escape(title)+'</title>',"",
         f'<rect width="{width}" height="{height}" rx="21" fill="#0b202b"/>',
         '<g font-family="DejaVu Sans,Arial,sans-serif">']
    description=[title,note]

    def text(x,y,label,size,color=ink,weight=400,end=False):
        align="end" if end else "start"
        doc.append(f'<text x="{x}" y="{y}" text-anchor="{align}" font-size="{size}" '
                   f'font-weight="{weight}" fill="{color}">{escape(label)}</text>')

    def line(y):
        doc.append(f'<path d="M30 {y} H1002" stroke="{muted}"/>')

    def bar(x,y,w,h,color):
        doc.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="{h}" rx="4" fill="{color}"/>')

    text(30,35,"IGCC   /   "+lang("EXPERIMENT","ЭКСПЕРИМЕНТ"),14,green,700)
    text(1002,35,"GCC 16.2   ·   x86-64   ·   -O0 -g0",14,gray,500,True)
    text(30,76,title,28,ink,700)
    text(30,106,note,17,gray)
    line(130)
    rows=report["rounds"]
    require(len(rows)==4,"four rotations")
    values=[median(r[key]["ns"] for r in rows)/1e9 for key in SIDES]
    labels=["GNU GCC 16.2","ig++ exp2",lang("Prototype, serial","Прототип, по очереди"),
            lang("Prototype, parallel","Прототип, параллельно")]
    colors=[water,water,sand,green]
    for i,(name,n,color) in enumerate(zip(labels,values,colors,strict=True)):
        y=170+47*i
        text(30,y,name,18,ink,500)
        bar(254,y-17,561,19,"#153643")
        bar(254,y-17,561*n/max(values),19,color)
        text(915,y,sec(n),18,color,700,True)
        ratio=median(r["gnu"]["ns"]/r[SIDES[i]]["ns"] for r in rows)
        text(1002,y,"×"+fmt(ratio),16,color,600,True)
        description.append(name+" "+sec(n))
    line(345)
    mib=report["base"]["retain"]["parent_rss_kib"]/1024
    first=report["base"]["retain"]["ns"]/1e9
    memory=fmt(mib/1024)+lang(" GiB"," ГиБ")
    detail=lang(f"First run {sec(first)}   ·   Paused compiler {memory} resident   ·   Up to two active jobs",
                f"Первый запуск {sec(first)}   ·   Сохранённый GCC {memory}   ·   До двух активных задач")
    text(30,380,detail,17,ink,600)
    caution=lang("Four rotations. Two specific edits, preserved compiler state and assembly. No PCH or linking.",
                 "Четыре круга. Две заданные правки, сохранены состояние GCC и ассемблер. Без PCH и линковки.")
    verify=lang("Reference checks timed separately. This research code is absent from all igcc packages.",
                "Сверка с полной сборкой вне замера. В пакетах igcc этого экспериментального режима нет.")
    text(30,418,caution,15,gray)
    text(30,450,verify,15,gray)
    doc[2]='<desc id="description">'+escape(". ".join(description+[detail,caution,verify]))+'</desc>'
    doc+=["</g>","</svg>"]
    content="\n".join(doc)+"\n"
    ElementTree.fromstring(content)
    return content


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--check",action="store_true")
    args=cli.parse_args()
    full=read("safe-full")
    with redirect_stdout(StringIO()):
        validate(full,parent.read("full"),True,True)
    for code in ("en","ru"):
        path=RESULTS.parent/("comparison-"+code+".svg")
        raw=chart(full,code=="ru")
        if args.check:
            require(path.read_text()==raw,"regenerate chart")
        else:
            path.write_text(raw)
