#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render timing medians at the three measured levels of parallelism."""
from argparse import ArgumentParser
from html import escape
import gzip
import json

from verify_scale import BASE,HERE,RESULTS,metrics,need

LEVELS=(2,6,12)
LABELS={"gnu":"GNU GCC 16.2","exp2":"ig++ exp2","lab5":"igcc-lab (lab5)","angle":"+ #include <…>"}
COLORS=("#637a8b","#93afbd","#e3b05f","#56dfbf")


def sample(n):
    file=RESULTS/"balanced.json.gz" if n==2 else BASE/f"j{n}-balanced.json.gz"
    data=json.load(gzip.open(file))
    need(data["jobs"]==n and data["mode"]=="balanced","wrong trial")
    sizes={s:sum(r["side"]==s for r in data["runs"]) for s in LABELS}
    need(set(sizes.values())==({2} if n==6 else {4}),"wrong repeat count")
    return metrics(data)


def chart(ru):
    title="Qt Creator   /   QmlPuppetCommunication"
    sub=("48 объектов  ·  Qt 6.8.2  ·  Debug  ·  без PCH, unity и кеша объектов" if ru else
         "48 objects  ·  Qt 6.8.2  ·  Debug  ·  no PCH, unity build or object cache")
    description=("Медианы времени в секундах. Короче — быстрее." if ru else
                 "Medians in seconds. Shorter bars are faster.")
    phases=["С нуля","Четыре правки"] if ru else ["Clean build","Four edits"]
    out=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 845" width="1100" height="845" role="img">',
         f"<title>{title}</title>",f"<desc>{description}</desc>",
         '<rect width="1100" height="845" rx="20" fill="#0c1d2c"/>',
         '<g font-family="DejaVu Sans,Arial,sans-serif" fill="#f7fbfd">']
    def text(x,y,v,n=18,w=500,c="#f7fbfd",end=False):
        side="end" if end else "start"
        out.append(f'<text x="{x}" y="{y}" fill="{c}" font-size="{n}" font-weight="{w}" '
                   f'text-anchor="{side}">{escape(v)}</text>')
    def box(x,y,w,h,c):
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="5" fill="{c}"/>')
    def number(x):
        s=f"{x:.2f}"
        return s.replace(".",",") if ru else s
    text(34,47,title,29,700)
    text(34,82,sub,19,450,"#b6cbdb")
    all_data={j:sample(j) for j in LEVELS}
    for col,x in enumerate((270,700)):
        text(x,133,phases[col],21,680)
    text(34,133,"Медиана, с" if ru else "Median, s",19,500,"#b6cbdb")
    for n,(jobs,values) in enumerate(all_data.items()):
        y=156+204*n
        box(24,y,1052,192,"#142c3d")
        text(40,y+30,f"-j{jobs}",21,720,"#bce9de")
        for col,x in enumerate((270,700)):
            top=max(v[key][col] for v in all_data.values() for key in LABELS)
            speed=values["gnu"][col]/values["angle"][col]
            note=("к GCC" if ru else "vs GCC")
            text(x+352,y+30,"×"+number(speed)+" "+note,18,700,COLORS[-1],True)
            for i,(key,name) in enumerate(LABELS.items()):
                bar=y+47+36*i
                if not col:
                    text(42,bar+17,name,18,620,COLORS[i] if i==3 else "#e6eef2")
                t=values[key][col]
                box(x,bar,279,19,"#203e51")
                box(x,bar,round(279*t/top,2),19,COLORS[i])
                text(x+352,bar+17,number(t),18,620,COLORS[-1] if i==3 else "#e6eef2",True)
    text(34,795,description,18,400,"#c4d7e0")
    counts=("Повторов на вариант" if ru else "Runs per variant")
    text(34,823,counts+"   -j2 × 4   /   -j6 × 2   /   -j12 × 4      ·      Ryzen 5 3600    /    mold",16,450,"#9bb6c6")
    return "\n".join([*out,"</g></svg>",""])


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--check",action="store_true")
    args=p.parse_args()
    for language in ("en","ru"):
        filename=HERE/("angle-"+language+".svg")
        value=chart(language=="ru")
        if args.check:
            need(filename.read_text()==value,"stale chart")
        else:
            filename.write_text(value)
