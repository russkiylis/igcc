#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render the compiler and archive comparisons directly from their rotated trials."""
from argparse import ArgumentParser
from html import escape
import gzip
import json
from statistics import median

import verify_writers as v
from verify_writers import HERE,digest,need,qt

ROOT=HERE/"intel/results"
LABELS={"gnu/gnu":"GCC 16.2 · GNU ar","exp2/gnu":"ig++ exp2 · GNU ar",
        "lab6/gnu":"lab6 · GNU ar","lab6/native":"lab6 · igcc-archive",
        "gnu/native":"GCC 16.2 · igcc-archive","exp2/native":"ig++ exp2 · igcc-archive",
        "lab6/llvm":"lab6 · llvm-ar"}
COLORS=("#92a7b6","#89c2f9","#e8ba70","#55e4bf")


def read(key):
    data=gzip.decompress((ROOT/(key+".json.gz")).read_bytes())
    need(digest(data)==json.loads((ROOT/"identity.json").read_bytes())[key],"record changed")
    return json.loads(data)


def values(study):
    rows={}
    for r in study["runs"]:
        k=r["side"]+"/"+r["writer"]
        edit=r["steps"][1:]
        lib=[ev["edges"][qt.LIB] for ev in edit]
        fields=(sum(y-x for x,y in lib)/1000,sum(t["ns"] for t in edit)/1e9)
        need(0<fields[0]<fields[1],"library outside rebuild")
        rows.setdefault(k,[]).append(fields)
    return {k:[median(col) for col in zip(*samples,strict=True)] for k,samples in rows.items()}


def chart(first,second,ru=False,*,host='intel'):
    def num(x):
        value=f"{x:.2f}"
        return value.replace(".",",") if ru else value

    def text(x,y,label,size=18,color="#ecf5fb",bold=500,side="start"):
        out.append(f'<text x="{x}" y="{y}" text-anchor="{side}" fill="{color}" '
                   f'font-size="{size}" font-weight="{bold}">{escape(label)}</text>')

    def rect(x,y,w,h,fill,r=4):
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}"/>')

    title=("16 правок в Qt Creator и 16 линковок" if ru else "16 edits and 16 relinks in Qt Creator")
    cpu="Ryzen 5 3600" if host=="amd" else "Core i3 M 380"
    note=f"QmlPuppetCommunication   /   {cpu}   /   C++20 Debug   /   Ninja -j2   /   mold"
    out=['<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="700" viewBox="0 0 1100 700" role="img">',
         f"<title>{title}</title>",f"<desc>{note}</desc>",'<g font-family="DejaVu Sans,Arial,sans-serif">']
    rect(0,0,1100,700,"#0b1c2b",20)
    text(30,44,title,28,bold=700)
    text(31,77,note,18,"#b6cada")
    text(1068,43,"igcc-archive",21,COLORS[-1],700,"end")
    for i,series in enumerate((first,second)):
        y=96+252*i
        rect(22,y,1056,240,"#142c3d",12)
        headings=(("Четыре прогона","Два прогона") if ru else ("Four runs","Two runs"))
        text(43,y+35,headings[i],19,bold=700)
        text(43,y+58,"Медиана, секунды" if ru else "Median, seconds",16,"#abc3d5")
        order=(["gnu/gnu","exp2/gnu","lab6/gnu","lab6/native"] if not i else
               ["gnu/native","exp2/native","lab6/llvm","lab6/native"])
        need(set(order)==series.keys(),"series names")
        for col,x in enumerate((312,700)):
            groups=(("В том числе архив","Вся пересборка") if ru else ("Archive step","Whole rebuild"))
            text(x,y+35,groups[col],19,bold=650)
            scale=max(v[col] for v in series.values())
            base=series[order[0]][col]
            text(x+356,y+35,"×"+num(base/series[order[-1]][col]),19,COLORS[-1],700,"end")
            for j,k in enumerate(order):
                line=y+74+40*j
                color=COLORS[j] if j==3 else "#f0f8fd"
                if not col:
                    text(43,line+17,LABELS[k],18,color,680 if j==3 else 500)
                rect(x,line,264,19,"#213f52")
                rect(x,line,round(264*series[k][col]/scale,2),19,COLORS[j])
                text(x+356,line+17,num(series[k][col]),18,color,620,"end")
    footer=(("Архив уже входит в общее время. У каждой группы своя шкала. Чем короче полоска, тем быстрее.",
             "Множитель сравнивает первую и последнюю строки. Без PCH, unity и кеша объектов.") if ru else
            ("Archive time is part of the total. Each group has its own scale. Shorter bars are faster.",
             "Ratios compare the first row with the last. No PCH, unity build or object cache."))
    for i,s in enumerate(footer):
        text(32,636+30*i,s,17,"#b6cada")
    return "\n".join([*out,"</g></svg>",""])


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--check",action="store_true")
    cli.add_argument("--host",choices=("amd","intel"),default="intel")
    args=cli.parse_args()
    if args.host=="amd":
        import timing_summary
        metrics=timing_summary.read()
        a,b=({key:[row[2],row[1]] for key,row in metrics[k].items()} for k in ("balanced","writers"))
        folder=HERE/"linked"
    else:
        v.verify("intel")
        a,b=map(lambda k:values(read(k)),("balanced","writers"))
        folder=HERE
    for lang in ("en","ru"):
        f=folder/("archives-"+lang+".svg")
        s=chart(a,b,lang=="ru",host=args.host)
        if args.check:
            need(f.read_text()==s,"outdated chart")
        else:
            f.write_text(s)
