#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render an equal-scale comparison from the four rotations, excluding the pilot."""
from argparse import ArgumentParser
from html import escape
import json
from statistics import median
from xml.etree import ElementTree

from verify_guarded import HERE,RESULTS,check_qt,load,require


def chart(data,ru):
    def lang(en,rus):
        return rus if ru else en
    def sec(v):
        return f"{v:.2f}".replace(".",lang(".",","))+lang(" s"," с")
    def label(x,y,value,size=14,c="#bed0df",weight=400,end=False):
        pos="end" if end else "start"
        body.append(f'<text x="{x}" y="{y}" text-anchor="{pos}" font-size="{size}" fill="{c}" '
                    f'font-weight="{weight}">{escape(value)}</text>')
    title=lang("12 Qt Quick Templates sources","12 файлов Qt Quick Templates")
    desc=lang("Time to produce all 12 objects. The last two rows use the same experimental cc1plus.",
              "Время до получения 12 объектных файлов. В двух нижних строках один и тот же опытный cc1plus.")
    body=['<svg xmlns="http://www.w3.org/2000/svg" width="860" height="332" viewBox="0 0 860 332" '
          'role="img" aria-labelledby="t d" font-family="DejaVu Sans, sans-serif">',
          f'<title id="t">{title}</title><desc id="d">{desc}</desc>',
          '<rect width="860" height="332" rx="12" fill="#0d222e"/>']
    label(24,37,title,22,"#f2f7ff",700)
    label(834,36,lang("1 worker  ·  no link","1 процесс  ·  без линковки"),15,"#70efc0",600,True)
    label(24,66,lang("Median of four runs including setup. Both columns use the same scale.",
                     "Медиана четырёх серий с подготовкой парсера. Масштаб у колонок одинаковый."))
    label(221,103,"-O0 -g",16,"#edf5ff",700)
    label(544,103,"-O0 -g0",16,"#edf5ff",700)
    rows=(("plain","GCC 16.2"),("exp2","ig++ exp2"),
          ("independent",lang("Trial, independent","Опытный, отдельно")),
          ("shared",lang("Trial, shared","Опытный, совместно")))
    for j,(key,name) in enumerate(rows):
        y=138+j*37
        color="#70efc0" if j==3 else "#ffbf84" if j==2 else "#96ccff"
        label(24,y,name,15,"#f2f7ff")
        for x,series in zip((221,544),data,strict=True):
            v=median(t[key]["wall"] for t in series)/1e9
            require(len(series)==4 and 0<v<65,"chart bounds")
            width=v*3.45
            body.append(f'<rect x="{x}" y="{y-13}" width="{width:.2f}" height="14" rx="3" fill="{color}"/>')
            label(round(x+width+9),y,sec(v),15,color,600)
    body.append('<path d="M24 273 H836" stroke="#294959"/>')
    label(24,305,lang("Same experimental compiler in both lower rows. Only the last run mode shares header state.",
                      "Внизу — один и тот же компилятор. В последней строке он разбирает общий заголовок один раз."),14)
    body.append("</svg>")
    doc=("\n".join(body)+"\n").encode()
    ElementTree.fromstring(doc)
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--write",action="store_true")
    opts=p.parse_args()
    meta=json.loads((RESULTS/"identity.json").read_bytes())
    data=[]
    for profile in ("debug","lean"):
        d=load("qt-"+profile+"-full",meta)
        check_qt(d,profile,"full")
        data.append(d["times"])
    for lang in ("en","ru"):
        dest=HERE/("templates-"+lang+".svg")
        raw=chart(data,lang=="ru")
        if opts.write:
            dest.write_bytes(raw)
        require(dest.read_bytes()==raw,"regenerate chart")
