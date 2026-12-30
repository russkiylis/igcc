#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build both views directly from the verified session records."""
from argparse import ArgumentParser
from html import escape
import gzip
import json
import sys

from verify_pool import HERE, RESULTS, metrics, require
import verify_pair


def numbers(pair):
    def data(where,mode):
        return json.loads(gzip.decompress((where/(mode+".json.gz")).read_bytes()))
    if pair:
        doc = data(verify_pair.RESULTS,"balanced")
        return verify_pair.metrics(doc)
    return {**metrics(data(RESULTS,"reference")), **metrics(data(RESULTS,"balanced"))}


def view(ru,pair):
    values = numbers(pair)
    if pair:
        title = "Два компонента Qt Quick" if ru else "Two Qt Quick controls"
        phases = (("Чистая сборка архива","Две правки") if ru else
                  ("Clean static library","Two edits"))
        labels = dict(zip(("serial","pair1","parallel","pair2"),
                      (["По очереди","По очереди, группа","Одновременно","Одновременно, группа"] if ru else
                       ["Serial","Serial, grouped","Parallel","Parallel, grouped"]),strict=True))
        foot = ("Два файла C++  ·  сборка архива  ·  4 повтора  ·  без PCH" if ru else
                "Two C++ files  ·  archive included  ·  4 rounds  ·  no PCH")
        accent = ("pair1","pair2")
    else:
        title = "Qt Creator   /   sdktool" if ru else "Qt Creator   /   sdktool"
        phases = (("Чистая сборка","12 правок по кругу") if ru else
                  ("Clean build","12 edits in rotation"))
        labels = {"gnu":"GNU GCC 16.2","exp2":"ig++ exp2","lab5":"lab5",
                  "extra":"lab5 + 2 места" if ru else "lab5 + 2 slots"}
        foot = ("25 файлов  ·  с линковкой  ·  2 повтора для GNU и exp2, 4 для lab5  ·  без PCH" if ru else
                "25 files  ·  link included  ·  2 rounds for GNU and exp2, 4 for lab5  ·  no PCH")
        accent = ("extra",)
    sub = ("Медиана в секундах. Короче — быстрее." if ru else
           "Median seconds. Shorter bars are faster.")
    result = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 624" role="img">',
              '<title>'+title+'</title>','<desc>'+sub+' '+foot+'</desc>',
              '<rect width="1000" height="624" rx="12" fill="#112b39"/>',
              '<g font-family="DejaVu Sans, sans-serif" fill="#f3f8f8">']
    def label(x,y,s,size=18,weight=450,col="#eef7fa",end=False):
        anchor = "end" if end else "start"
        result.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                      f'text-anchor="{anchor}" fill="{col}">{escape(s)}</text>')
    label(34,45,title,28,700)
    label(965,45,"-O0 -g    Ninja -j2",19,600,"#9ebec8",True)
    label(34,80,sub,19,450,"#c5dae2")
    width = 540/max(max(values[name][:2]) for name in labels)
    for i,phase in enumerate(phases):
        top = 104+i*235
        result.append(f'<path d="M34 {top}H966" stroke="#3a5562"/>')
        label(34,top+35,phase,21,700)
        for j,(name,text) in enumerate(labels.items()):
            y = top+55+41*j
            col = "#5ce0bd" if name in accent else ("#99c7fa" if j%2 else "#b0c0cb")
            v = values[name][i]
            label(34,y+19,text,17,570,col)
            result.append(f'<rect x="288" y="{y}" width="{v*width:.2f}" height="24" rx="3" fill="{col}"/>')
            number = f"{v:.3f}"
            label(965,y+19,number.replace(".",",")+" с" if ru else number+" s",19,660,col,True)
    label(34,600,foot,17,450,"#c5dae2")
    result.append("</g></svg>")
    return "\n".join(result)+"\n"


if __name__=="__main__":
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("--check",action="store_true")
    args=opt.parse_args()
    for pair in (False,True):
        for lang in ("en","ru"):
            name = ("two-" if pair else "pool-")+lang+".svg"
            page = view(lang=="ru",pair)
            path = HERE/name
            if args.check:
                require(path.read_bytes()==page.encode(),"changed chart "+name)
            else:
                path.write_text(page)
