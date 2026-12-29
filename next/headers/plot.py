#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build bilingual charts from the two balanced release benchmarks."""
from argparse import ArgumentParser
import gzip
from html import escape
import json
from pathlib import Path
from statistics import median
from xml.etree import ElementTree

HERE=Path(__file__).resolve().parent
LABELS={"plain":"GCC 16.2","default":"ig++ exp2","lab4":"lab4","trial":"lab5  --guards"}
INK={"plain":"#ffc58a","default":"#91caff","lab4":"#cbb6ff","trial":"#61e9be"}


QML={"plain":"GCC 16.2","default":"ig++ exp2","extended":"lab5"}
INK["extended"]=INK["trial"]


def stats(document,qml=False):
    labels=QML if qml else LABELS
    rounds=6 if qml else 4
    if (document["mode"]!=("release" if qml else "balanced") or document["jobs"]!=2
            or len(document["runs"])!=rounds*len(labels)):
        raise ValueError("only complete rotations qualify")
    def times(run):
        values=[s["wall"]/1e9 for s in run["steps"]]
        if len(values)!=(5 if qml else 7) or min(values)<=0:
            raise ValueError("expected a fresh build followed by the selected edits")
        return [values[0],sum(values[1:]),sum(values)+run["close_ns"]/1e9,*values[1:]]
    rows={k:[times(r) for r in document["runs"] if r["side"]==k] for k in labels}
    if any(len(r)!=rounds for r in rows.values()):
        raise ValueError("missing trial")
    return {k:[median(c) for c in zip(*v,strict=True)] for k,v in rows.items()},rows


def plot(series,ru,qml=False):
    def say(en,local):
        return local if ru else en
    def fmt(x):
        return f"{x:.2f}".replace(".",say(".",","))
    title=say("Qt Quick Templates  /  12 C++ files","Qt Quick Templates  /  12 файлов C++")
    info=say("Median seconds through static archive creation. Shorter bars are faster.",
             "Медианы в секундах до создания статической библиотеки. Чем короче, тем быстрее.")
    names=(say("Clean build","Сборка с нуля"),say("Six edits in two files","Шесть правок в двух файлах"))
    labels=QML if qml else LABELS
    if qml:
        title=say("Qt Quick  /  12 QML files in subdirectories","Qt Quick  /  12 файлов QML в подпапках")
        info=say("Median seconds including code generation and linking. Shorter bars are faster.",
                 "Медианы в секундах с генерацией кода и линковкой. Чем короче, тем быстрее.")
        names=(names[0],say("Four edits in two files","Четыре правки в двух файлах"))
    desc=info+" "+" ".join(f"{names[i]} — "+", ".join(labels[k]+" "+fmt(v[i])
                        for k,v in series.items())+"." for i in range(2))
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="465" viewBox="0 0 1120 465" role="img" aria-labelledby="title desc">',
         f'<title id="title">{escape(title)}</title><desc id="desc">{escape(desc)}</desc>',
         '<rect width="1120" height="465" rx="23" fill="#102633"/>',
         '<g font-family="DejaVu Sans, Arial, sans-serif">']
    def label(x,y,text,size=21,color="#f1f7ff",weight=400,end=False):
        align="end" if end else "start"
        out.append(f'<text x="{x}" y="{y}" font-weight="{weight}" fill="{color}" font-size="{size}" text-anchor="{align}">{escape(text)}</text>')
    muted="#c2d7e1"
    label(34,51,title,31,weight=700)
    label(1085,48,"-O0 -g   ·   Ninja -j2",20,muted,700,True)
    label(35,87,info,19,muted)
    out.append('<path d="M34 112H1086 M34 375H1086" stroke="#406273" stroke-width="1.5"/>')
    anchors=(247,688)
    for x,name in zip(anchors,names,strict=True):
        label(x,151,name,21,weight=700)
    maximum=max(max(v[:2]) for v in series.values())
    for index,(key,name) in enumerate(labels.items()):
        y=(209+61*index) if qml else (198+48*index)
        label(35,y,name,22,INK[key],700)
        for i,x in enumerate(anchors):
            size=series[key][i]*295/maximum
            out.extend([f'<rect x="{x}" y="{y-17}" rx="7" width="295" height="18" fill="#233f50"/>',
                        f'<rect x="{x}" y="{y-17}" rx="7" width="{size:.2f}" height="18" fill="{INK[key]}"/>'])
            label(x+393,y,fmt(series[key][i]),22,weight=700,end=True)
    rounds=say("6 rounds","6 раундов") if qml else say("4 rounds","4 раунда")
    label(35,410,"Qt 6.8.2  ·  Ryzen 5 3600  ·  "+rounds+say("  ·  Same scale on both sides",
          "  ·  Единая шкала в обоих столбцах"),18,muted)
    note=say("No PCH, unity builds or object cache. ","Без PCH, unity-сборки и кеша объектов. ")
    mode=say("Default lab5 settings, mold linker.","Базовые настройки lab5, линковщик mold.") if qml else say(
        "Both lab versions use --overlap.","Обе версии lab используют --overlap.")
    label(35,440,note+mode,18,muted)
    out.append("</g></svg>")
    xml="\n".join(out)+"\n"
    ElementTree.fromstring(xml)
    return xml


def compare(rows,qml=False):
    candidate="extended" if qml else "trial"
    for k in rows:
        if k==candidate:
            continue
        for n,stage in enumerate(("clean","edits","session")):
            pairs=[a[n]/b[n] for a,b in zip(rows[k],rows[candidate],strict=True)]
            print(k,stage,"median and span",*(f"{v:.3f}" for v in (median(pairs),min(pairs),max(pairs))))
        wins=sum(v>w for a,b in zip(rows[k],rows[candidate],strict=True)
                    for v,w in zip(a[3:],b[3:],strict=True))
        print(k,wins,"of 24 edits faster with lab5")


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--check",action="store_true")
    args=cli.parse_args()
    for tag,filename in (("templates","results/templates-balanced.json.gz"),("qml","qml/results/release.json.gz")):
        data=json.loads(gzip.decompress((HERE/filename).read_bytes()))
        qml=tag=="qml"
        table,runs=stats(data,qml)
        print(tag)
        for key,v in table.items():
            print(key,*(f"{s:.5f}" for s in v[:3]))
        compare(runs,qml)
        for lang in ("en","ru"):
            name=HERE/(tag+"-"+lang+".svg")
            wanted=plot(table,lang=="ru",qml)
            if args.check:
                if name.read_text()!=wanted:
                    raise SystemExit("different chart "+name.name)
            else:
                name.write_text(wanted)
