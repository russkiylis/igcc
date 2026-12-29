#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Only use the four balanced repetitions. Keep the single screen separate."""
from argparse import ArgumentParser
from html import escape
import json
from statistics import median
from xml.etree import ElementTree

from verify_thin import HERE,RESULTS,read,require,totals,validate

NAMES={"gnu":"GNU ar","gnu-thin":"GNU ar --thin","llvm":"LLVM ar","llvm-thin":"LLVM ar --thin"}


def chart(doc,ru):
    def lang(a,b):
        return b if ru else a
    def sec(x):
        return f"{x:.2f}".replace(".",lang(".",","))+lang(" s"," с")
    def label(x,y,text,px=14,tint="#c9d9e6",weight=400,end=False):
        pos="end" if end else "start"
        svg.append(f'<text x="{x}" y="{y}" text-anchor="{pos}" font-size="{px}" fill="{tint}" '
                   f'font-weight="{weight}">{escape(text)}</text>')
    title=lang("16 C++ edits through linking","16 правок C++ с линковкой")
    desc=lang("Total edit time and time in the archive tools, in seconds. Shorter is faster.",
              "Общее время пересборок и время на обновление библиотеки в секундах. Короче значит быстрее.")
    svg=['<svg xmlns="http://www.w3.org/2000/svg" width="800" height="320" viewBox="0 0 800 320" '
         'role="img" aria-labelledby="t d" font-family="DejaVu Sans, sans-serif">',
         f'<title id="t">{title}</title><desc id="d">{desc}</desc>',
         '<rect width="800" height="320" rx="14" fill="#0d222e"/>']
    label(24,36,title,22,"#f2f7ff",700)
    label(776,35,"Qt Creator sdktool  ·  Debug",14,"#70efc0",600,True)
    label(24,65,lang("Median of 4 runs. Both columns use the same scale.",
                     "Медиана четырёх серий. У обеих колонок один масштаб."))
    label(190,101,lang("Whole rebuilds","Вся пересборка"),14,"#edf5ff",700)
    label(517,101,lang("Inside ar + ranlib","Из них ar + ranlib"),14,"#edf5ff",700)
    for j,(side,name) in enumerate(NAMES.items()):
        data=[totals(r) for r in doc["runs"] if r["side"]==side]
        elapsed,archive=(median(t[i] for t in data) for i in (1,2))
        require(len(data)==4 and 0<archive<elapsed<=14,"chart data")
        y=137+j*36
        label(24,y,name,15,"#f2f7ff")
        for x,v,color in ((190,elapsed,"#96ccff" if j<3 else "#70efc0"),(517,archive,"#ffbe88")):
            width=v*16
            svg.append(f'<rect x="{x}" y="{y-13}" width="{width:.2f}" height="14" rx="3" fill="{color}"/>')
            label(round(x+width+9),y,sec(v),15,color,600)
    svg.append('<path d="M24 269 H776" stroke="#294959"/>')
    label(24,298,"igcc-lab 0.5.1 lab4   /   -O0 -g   /   Ninja -j2   /   mold   /   Ryzen 5 3600",13)
    svg.append("</svg>")
    data=("\n".join(svg)+"\n").encode()
    ElementTree.fromstring(data)
    return data


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--write",action="store_true")
    opt=p.parse_args()
    cache=json.loads((RESULTS/"identity.json").read_text())
    doc=read(RESULTS/"debug-balanced.json.gz",cache["reports"]["debug-balanced"])
    validate(doc,"debug","balanced")
    for locale in ("en","ru"):
        output=HERE/("edits-"+locale+".svg")
        content=chart(doc,locale=="ru")
        if opt.write:
            output.write_bytes(content)
        require(output.read_bytes()==content,"stale chart")
