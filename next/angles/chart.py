#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Create compact comparison panels from the two balanced runs."""
from argparse import ArgumentParser
from html import escape
import json
from statistics import median

import verify_compare as v
from verify_compare import need, lab

LABELS={"gnu":"GNU GCC 16.2","exp2":"ig++ exp2","lab5":"igcc-lab lab5","lab6":"lab6 --angles"}
COLORS=("#849cab","#8bc5ed","#f2b96f","#55e4bf")
MODELS={"amd":"Ryzen 5 3600","intel":"Core i3 M 380"}


def sample(host):
    if host=="amd":
        d=v.prototype("balanced")
    else:
        index=json.loads((v.folder(host)/"identity.json").read_bytes())
        d=v.evidence(host,"balanced",index["balanced"])
        v.validate(d,host,"balanced",v.reference(False),v.engines(v.reference(False)))
    result={}
    for key in LABELS:
        side="angle" if host=="amd" and key=="lab6" else key
        rows=[v.test.run.totals(r) for r in d["runs"] if r["side"]==side]
        need(len(rows)==4,"expected four runs")
        result[key]=[median(values)/1e9 for values in zip(*rows,strict=True)]
    return result


def panel(data,ru):
    def number(v):
        text=f"{v:.2f}"
        return text.replace(".",",") if ru else text

    def text(x,y,s,n=18,color="#ecf5fb",bold=500,right=False):
        side="end" if right else "start"
        buf.append(f'<text x="{x}" y="{y}" text-anchor="{side}" fill="{color}" '
                   f'font-size="{n}" font-weight="{bold}">{escape(s)}</text>')

    def rect(x,y,w,h,color,r=5):
        buf.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{color}"/>')

    title="Qt Creator   /   QmlPuppetCommunication"
    note=("48 объектов · Debug · без PCH, unity и кеша объектов" if ru else
          "48 objects · Debug · no PCH, unity or object cache")
    buf=['<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="686" viewBox="0 0 1100 686" role="img">',
         f"<title>{title}</title>",f"<desc>{note}</desc>",'<g font-family="DejaVu Sans,Arial,sans-serif">']
    rect(0,0,1100,686,"#0b1c2b",20)
    text(30,46,title,28,bold=700)
    text(30,80,note,19,"#b6cada")
    text(1066,45,"lab6   /   amd64",19,COLORS[-1],700,True)
    text(1066,80,"Qt 6.8.2    •    -j2",18,"#b6cada",500,True)
    for i,host in enumerate(MODELS):
        v=data[host]
        y=105+250*i
        rect(22,y,1056,238,"#142c3d",13)
        text(43,y+36,MODELS[host],21,"#ffffff",700)
        legend=(("пакет · без AVX" if ru else "package · no AVX") if host=="intel" else
                ("прототип · AVX2" if ru else "prototype · AVX2"))
        text(43,y+62,legend,16,"#abc3d5")
        for col,x in enumerate((279,687)):
            title=(("С нуля","Четыре правки") if ru else ("Clean build","Four edits"))[col]
            text(x,y+34,title,19,bold=680)
            ratio=v["gnu"][col]/v["lab6"][col]
            text(x+363,y+34,"×"+number(ratio)+(" к GCC" if ru else " vs GCC"),17,COLORS[-1],700,True)
            scale=max(row[col] for row in v.values())
            for j,(key,label) in enumerate(LABELS.items()):
                bar=y+72+j*40
                if not col:
                    if host=="amd" and key=="lab6":
                        label="lab6 · прототип" if ru else "lab6 prototype"
                    text(43,bar+18,label,18,COLORS[j] if j==3 else "#f2f5fa",680 if j==3 else 500)
                rect(x,bar,268,20,"#213f52")
                rect(x,bar,round(268*v[key][col]/scale,2),20,COLORS[j])
                text(x+363,bar+18,number(v[key][col]),19,COLORS[j] if j==3 else "#f2f5fa",640,True)
    foot=("Медиана четырёх запусков, секунды. Для каждой группы своя шкала. Короче — быстрее." if ru else
          "Median of four runs, seconds. Each group has its own scale. Shorter bars are faster.")
    text(32,635,foot,18,"#c8d9e6")
    text(32,664,("Время включает создание библиотеки и линковку с mold." if ru else
                 "Includes static library creation and linking with mold."),17,"#9fbccc")
    return "\n".join([*buf,"</g></svg>",""])


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--check",action="store_true")
    opt=cli.parse_args()
    d={host:sample(host) for host in MODELS}
    for lang in ("en","ru"):
        p=lab.HERE/("lab6-"+lang+".svg")
        s=panel(d,lang=="ru")
        if opt.check:
            need(p.read_text()==s,"stale package chart")
        else:
            p.write_text(s)
