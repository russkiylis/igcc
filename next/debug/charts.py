#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recompute bars and tables from release records, preserving separate benchmark scales."""
from argparse import ArgumentParser
from html import escape
from statistics import median
import json
from xml.etree import ElementTree

from verify_debug import HERE, RESULTS, apps, extra, load, need

PAGES={"debug":("sdktool-debug-balanced","controls-debug-balanced"),
       "lean":("sdktool-lean-balanced","controls-lean-quick")}
LABELS={"plain":"GCC 16.2","default":"ig++ exp2","lab3":"lab3","live":"lab4"}
COLORS={"plain":"#ffbe88","default":"#95caff","lab3":"#c4b6f4","live":"#71efc1"}
TITLES={"sdktool":"Qt Creator sdktool","controls":"Qt Quick  ·  64 QML","tasks":"QtConcurrent  ·  AUTOMOC"}


def fmt(x,ru=False):
    return f"{x:.2f}".replace(".","," if ru else ".")


def stats(doc):
    return {k:dict(n=n,clean=cold,edits=edits,total=total)
            for k,n,cold,edits,total in apps.old.summarize(doc)}


def draw(page,data,ru=False):
    def say(en,local):
        return local if ru else en

    debug=page=="debug"
    flags="-O0 -g" if debug else "-O0 -g0"
    title=say("C++ builds and edits","Сборка и правки C++")+"   /   "+flags
    ink,soft,line="#f1f7ff","#bcd0dc","#365365"
    h=803 if debug else 762
    intro=say("Median seconds through linking. Shorter is faster. The two columns have independent scales.",
              "Медианы в секундах с линковкой. Чем короче, тем быстрее. У столбцов разные шкалы.")
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="{h}" viewBox="0 0 1120 {h}" '
         'role="img" aria-labelledby="title desc">','<title id="title">'+escape(title)+'</title>',"",
         f'<rect width="1120" height="{h}" rx="22" fill="#0b202b"/>',
         '<g font-family="DejaVu Sans,Arial,sans-serif">']
    desc=[title,intro]

    def text(x,y,s,z=18,color=ink,strong=False,align="start"):
        out.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{z}" '
                   f'font-weight="{700 if strong else 400}" text-anchor="{align}">{escape(s)}</text>')

    def bar(x,y,w,c):
        out.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="18" rx="4" fill="{c}"/>')

    text(38,50,title,31,ink,True)
    text(1082,49,"igcc-lab  /  0.5.1 lab4",18,COLORS["live"],True,"end")
    text(38,87,intro,18,soft)
    y=112
    for key in PAGES[page]:
        doc=data[key]
        times=stats(doc)
        order=[s for s in LABELS if s in times]
        project=doc["project"]
        count=25 if project=="sdktool" else 70
        n=times["plain"]["n"]
        need(n in (3,4) and len(order)==n and all(r["n"]==n for r in times.values()),"unbalanced series")
        height=116+n*41
        out.append(f'<path stroke="{line}" d="M38 {y}h1044M647 {y+59}v{height-83}"/>')
        text(38,y+36,TITLES[project],23,ink,True)
        label=say(f"{count} objects   /   {n} runs each",f"{count} объектов   /   по {n} запуска")
        text(1082,y+35,label,17,soft,False,"end")
        desc.extend((TITLES[project],label))
        for j,field,x in ((0,"clean",207),(1,"edits",679)):
            k=len(doc["edits"])
            title=say("Clean build","С нуля") if not j else say(f"{k} edits",f"{k} правок")
            ratio=times["plain"][field]/times["live"][field]
            top=max(r[field] for r in times.values())
            text(x,y+79,title,20,ink,True)
            text(x+400,y+79,fmt(ratio,ru)+"×",22,COLORS["live"],True,"end")
            desc.append(title)
            for i,side in enumerate(order):
                c=COLORS[side]
                elapsed=times[side][field]
                pos=y+119+41*i
                if not j:
                    text(38,pos,LABELS[side],19,c,side=="live")
                bar(x,pos-15,299,"#203e4f")
                bar(x,pos-15,299*elapsed/top,c)
                text(x+400,pos,fmt(elapsed,ru),20,c,side=="live","end")
                desc.append(LABELS[side]+" "+fmt(elapsed,ru))
        y+=height
    out.append(f'<path stroke="{line}" d="M38 {y}h1044"/>')
    foot=[say("Ratios compare GCC 16.2 with lab4 edit --overlap. No PCH, unity build or object cache.",
              "Ускорение lab4 edit --overlap к GCC 16.2. Без PCH, unity и кеша объектов."),
          say("Startup is included. Time spent editing, checking the programs and closing the session is excluded.",
              "Запуск входит в первый замер. Паузы, проверка программ и закрытие сессии исключены."),
          "Ryzen 5 3600   /   Debian 13 amd64   /   Qt 6.8.2   /   Ninja -j2   /   mold"]
    for i,s in enumerate(foot):
        text(38,y+35+i*32,s,17,soft)
    desc.extend(foot)
    out[2]='<desc id="desc">'+escape(". ".join(desc))+'</desc>'
    svg="\n".join([*out,"</g></svg>"])+"\n"
    ElementTree.fromstring(svg)
    return svg


def table(data,ru=False):
    rows=[]
    for key in (*PAGES["debug"],*PAGES["lean"],"tasks"):
        values=stats(data[key])
        flags="-Og -g" if key=="tasks" else "-O0 -g" if "-debug-" in key else "-O0 -g0"
        caption=TITLES[key.split("-")[0]].split("  ·  ")[0]+" "+flags
        cells=[fmt(values[k]["total"],ru) if k in values else "—" for k in LABELS]
        factor=values["plain"]["total"]/values["live"]["total"]
        rows.append("| "+" | ".join((caption,*cells,fmt(factor,ru)+"×"))+" |")
    return "\n".join(rows)


def paired(data,ru=False):
    out=[]
    for mode in ("debug","lean"):
        doc=data["sdktool-"+mode+"-dual"]
        need(doc["mode"]=="dual" and len(doc["runs"])==8,"overlap experiment")
        times=stats(doc)
        pairs=[]
        for i in range(0,8,2):
            row={r["side"]:sum(s["ns"] for s in r["steps"][1:]) for r in doc["runs"][i:i+2]}
            pairs.append(row["live"]/row["serial"]-1)
        percent=fmt(100*median(pairs),ru)+"%"
        out.append("| "+" | ".join(("-O0 "+("-g" if mode=="debug" else "-g0"),
                    fmt(times["serial"]["edits"],ru),fmt(times["live"]["edits"],ru),
                    percent,str(sum(x<0 for x in pairs))+"/4"))+" |")
    return "\n".join(out)


def counts(data):
    main=tuple(k for page in PAGES.values() for k in page)+("tasks",)
    controls=("sdktool-debug-dual","sdktool-lean-dual")
    for names in (main,controls):
        trials=[r for n in names for r in data[n]["runs"]]
        print(len(trials),"timed sessions",sum(len(r["steps"]) for r in trials),"links")


def read_page(page,info):
    result={}
    for name in PAGES[page]:
        doc=load(name,info)
        apps.check(doc,info["cc1plus"],*name.split("-"))
        result[name]=doc
    return result


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--write",action="store_true")
    parser.add_argument("--page",choices=PAGES)
    options=parser.parse_args()
    info=json.loads((RESULTS/"identity.json").read_text())
    data={}
    for page in ([options.page] if options.page else PAGES):
        data.update(read_page(page,info))
        for lang in ("en","ru"):
            path=HERE/(page+"-"+lang+".svg")
            svg=draw(page,data,lang=="ru")
            if options.write:
                path.write_text(svg)
            need(path.read_text()==svg,"stale chart "+path.name)
    if not options.page:
        data["tasks"]=load("tasks",info)
        extra.tasks(data["tasks"],info,False)
        for name in ("sdktool-debug-dual","sdktool-lean-dual"):
            data[name]=load(name,info)
            apps.check(data[name],info["cc1plus"],*name.split("-"))
        counts(data)
        text=(HERE/"RESULTS.md").read_text()
        for ru in (False,True):
            need(text.count(table(data,ru))==text.count(paired(data,ru))==1,"stale timing table")
