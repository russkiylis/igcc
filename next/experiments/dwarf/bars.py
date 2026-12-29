#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draw the two independently scaled sets of median session durations."""
from argparse import ArgumentParser
from html import escape
from statistics import median
from xml.etree import ElementTree as ET

from check_apps import bench, verify
from check_trials import HERE, need, read

SIDES=("plain","default","lab3","exp")
INK="#f0f7fb"
MUTE="#b6cad4"
COLORS=("#ffbe88","#8fcbff","#c7b7f8","#78edba")


def durations(doc):
    times={}
    for side in SIDES:
        runs=[bench.totals(t) for t in doc["runs"] if t["side"]==side]
        need(len(runs)==4,"balanced trials only")
        times[side]=[median(seq)/1e9 for seq in zip(*runs)]
    return times


def render(times,ru):
    def say(en,local):
        return local if ru else en

    def value(x):
        return f"{x:.2f}".replace(".","," if ru else ".")

    title=say("Qt Creator   /   sdktool in Debug","Qt Creator   /   sdktool в режиме Debug")
    subtitle=say("25 objects, then edits in two files. Times include linking. Shorter bars are faster.",
                 "25 объектов, затем правки в двух файлах. Время включает линковку. Короче — быстрее.")
    labels=("GCC 16.2","ig++ exp2","lab3",say("DWARF trial","Опытный"))
    out=['<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="472" viewBox="0 0 1100 472"'
         ' role="img" aria-labelledby="title desc">',
         '<title id="title">'+escape(title)+'</title>',"",
         '<rect width="1100" height="472" rx="22" fill="#0b202b"/>',
         '<g font-family="DejaVu Sans,Arial,sans-serif">']
    alt=[title,subtitle]

    def text(x,y,s,size=18,color=INK,bold=False,right=False):
        attrs=(' text-anchor="end"' if right else "")+(' font-weight="700"' if bold else "")
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}"{attrs}>{escape(s)}</text>')

    def bar(x,y,w,c):
        out.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="16" rx="6" fill="{c}"/>')

    text(36,52,title,31,INK,True)
    text(36,87,subtitle,18,MUTE)
    for j,x in enumerate((203,665)):
        unit=say("s","с")
        caption=say("Clean build","С нуля") if j==0 else say("12 edits","12 правок")
        text(x,148,caption,22,INK,True)
        alt.append(caption)
        limit=max(t[j] for t in times.values())
        for i,side in enumerate(SIDES):
            elapsed=times[side][j]
            y=194+i*45
            if not j:
                text(37,y,labels[i],20,COLORS[i],i==3)
            bar(x,y-15,288,"#1e3947")
            bar(x,y-15,elapsed/limit*288,COLORS[i])
            number=value(elapsed)+" "+unit
            text(x+396,y,number,20,COLORS[i],True,True)
            alt.append(labels[i]+" "+number)
        ratio=value(times["plain"][j]/times["exp"][j])
        delta=100*(1-times["exp"][j]/times["lab3"][j])
        line=say(ratio+"× vs GCC, time −"+value(delta)+"% vs lab3",
                 ratio+"× к GCC, время −"+value(delta)+"% к lab3")
        text(x,382,line,17,COLORS[-1],True)
        alt.append(line)
    out.append('<path d="M36 406H1064" stroke="#314d5d"/>')
    text(36,444,say("Medians of 4 sessions   /   -O0 -g   /   2 threads   /   no PCH or object cache   /   separate scales",
                    "Медианы 4 сеансов   /   -O0 -g   /   2 потока   /   без PCH и кеша объектов   /   разные шкалы"),17,MUTE)
    out[2]='<desc id="desc">'+escape(". ".join(alt))+'</desc>'
    out+=["</g>","</svg>",""]
    raw="\n".join(out)
    ET.fromstring(raw)
    return raw


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--write",action="store_true")
    options=p.parse_args()
    doc=read("sessions")
    verify(doc,read("pair")["exp"]["compiler"]["cc1plus"],"balanced","default")
    for lang in ("ru","en"):
        chart=HERE/("debug-"+lang+".svg")
        data=render(durations(doc),lang=="ru")
        if options.write:
            chart.write_text(data)
        need(chart.read_text()==data,"chart out of date")
