#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build bilingual SVG charts from verified build and edit sessions."""
from argparse import ArgumentParser
from html import escape
from xml.etree import ElementTree

from verify_editor import HERE, json, load, pair, require, RESULTS, summarize

PAGES={"sdktool":("lean","debug"), "qt":("tasks","controls")}
LABELS={"plain":"GCC 16.2","default":"ig++ exp2","lab2":"lab2","live":"lab3"}
COLORS={"plain":"#ffbe88","default":"#8fcbff","lab2":"#c7b7f8","live":"#78edba"}


def draw(page,data,ru):
    def say(en,local):
        return local if ru else en

    def fmt(x):
        return f"{x:.2f}".replace(".","," if ru else ".")

    sdk=page=="sdktool"
    order=list(LABELS) if sdk else ["plain","default","live"]
    height=796 if sdk else 714
    step=278 if sdk else 237
    title=say("Qt Creator  /  Editing two files","Qt Creator  /  Правки в двух файлах") if sdk else say(
        "Qt  /  Templates, threads and QML","Qt  /  Шаблоны, потоки и QML")
    intro=say("Seconds through linking. Shorter is faster. Each set of bars has its own scale.",
              "Секунды с линковкой. Короче — быстрее. У каждой группы своя шкала.")
    ink,soft,rule="#f2f8fc","#b5cbd8","#314d5d"
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="{height}" '
         f'viewBox="0 0 1120 {height}" role="img" aria-labelledby="title desc">',
         '<title id="title">'+escape(title)+'</title>',"",
         f'<rect width="1120" height="{height}" rx="22" fill="#0b202b"/>',
         '<g font-family="DejaVu Sans,Arial,sans-serif">']
    alt=[title,intro]

    def text(x,y,val,size=18,color=ink,strong=False,align="start"):
        out.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" '
                   f'font-weight="{700 if strong else 400}" text-anchor="{align}">{escape(val)}</text>')

    def rect(x,y,w,fill):
        out.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="18" rx="4" fill="{fill}"/>')

    text(38,51,title,31,ink,True)
    text(1080,50,"igcc-lab  /  0.5.1 lab3",18,COLORS["live"],True,"end")
    text(38,88,intro,18,soft)
    for index,key in enumerate(PAGES[page]):
        doc=data[key]
        times={s:(a,b) for s,n,a,b,c in summarize(doc)}
        require(set(times)==set(order),"unexpected compiler")
        count=len(doc["edits"])
        heading={"lean":"sdktool   /   -O0 -g0","debug":"sdktool   /   -O0 -g",
                 "tasks":"QtConcurrent   /   -Og -g   /   AUTOMOC",
                 "controls":"Qt Quick   /   -O0 -g0   /   64 QML"}[key]
        total={"tasks":2,"controls":70}.get(key,25)
        y=113+index*step
        out.append(f'<path stroke="{rule}" d="M38 {y}h1044M648 {y+57}v{step-80}"/>')
        text(38,y+36,heading,23,ink,True)
        count_label=f"{total} "+say("objects","объекта" if total==2 else "объектов")
        text(1080,y+36,count_label,17,soft,False,"end")
        alt.append(heading)
        for j,x in enumerate((207,680)):
            caption=say("Clean build","С нуля") if not j else say(f"{count} edits",f"{count} правок")
            ratio=times["plain"][j]/times["live"][j]
            top=max(t[j] for t in times.values())
            text(x,y+79,caption,20,ink,True)
            text(x+400,y+79,fmt(ratio)+"×",22,COLORS["live"],True,"end")
            alt.append(caption)
            for i,side in enumerate(order):
                elapsed=times[side][j]
                ypos=y+119+41*i
                color=COLORS[side]
                if not j:
                    text(38,ypos,LABELS[side],19,color,side=="live")
                rect(x,ypos-15,299,"#1e3947")
                rect(x,ypos-15,299*elapsed/top,color)
                text(x+400,ypos,fmt(elapsed),20,color,side=="live","end")
                alt.append(LABELS[side]+" "+fmt(elapsed))
    y=113+2*step
    out.append(f'<path stroke="{rule}" d="M38 {y}h1044"/>')
    repeats=say("Four sessions","Четыре сессии") if sdk else say("Three sessions","Три сессии")
    text(38,y+34,repeats+say(" per compiler, medians   /   lab3 speedup over GCC 16.2   /   No PCH, unity or object cache",
                           " на компилятор, медианы   /   lab3 к GCC 16.2   /   Без PCH, unity и кеша объектов"),17,soft)
    text(38,y+66,say("Startup is timed with the first build. Edit totals exclude typing, test execution and final shutdown.",
                      "Запуск входит в первую сборку. Паузы, выполнение тестов и закрытие сессии исключены."),17,soft)
    text(38,y+98,"Ryzen 5 3600   /   Debian 13 amd64   /   Qt 6.8.2   /   Ninja -j2   /   mold",17,soft)
    out[2]='<desc id="desc">'+escape(". ".join(alt))+'</desc>'
    svg="\n".join([*out,"</g></svg>"])+"\n"
    ElementTree.fromstring(svg)
    return svg


def table(data,ru):
    out=[]
    def fmt(k):
        return f"{k:.2f}".replace(".","," if ru else ".")
    for key,name in (("lean","sdktool · -O0 -g0"),("debug","sdktool · -O0 -g"),
                     ("tasks","QtConcurrent · -Og -g"),("controls","Qt Quick · -O0 -g0")):
        values={s:t for s,_,_,_,t in summarize(data[key])}
        ratio=values["plain"]/values["live"]
        cells=[fmt(values[s]) if s in values else "—" for s in LABELS]
        out.append("| "+" | ".join([name,*cells,fmt(ratio)+"×"])+" |")
    return "\n".join(out)


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--write",action="store_true")
    parser.add_argument("--page",choices=PAGES)
    opts=parser.parse_args()
    info=json.loads((RESULTS/"identity.json").read_text())
    data={}
    for name in ([opts.page] if opts.page else PAGES):
        for key in PAGES[name]:
            for suffix in ("","-check"):
                data[key+suffix]=load(key+suffix,info)
            pair(data,key)
        for lang in ("en","ru"):
            path=HERE/(name+"-"+lang+".svg")
            content=draw(name,data,lang=="ru")
            if opts.write:
                path.write_text(content)
            require(path.read_text()==content,"stale chart "+path.name)
    if not opts.page:
        text=(HERE/"RESULTS.md").read_text()
        for ru in (False,True):
            require(text.count(table(data,ru))==1,"stale session durations")
